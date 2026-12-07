"""Fit a small evidence-ranking fusion on earlier libraries, with whole-library holdouts."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from demo.library_transfer.fusion.reader import FEATURES, RAW_COUNT, Fusion
from demo.library_transfer.reader import DenseEncoder, Engine

HISTORY = [
    ("demo/governing_passage_trial/fixture", "corpus"),
    ("demo/governing_passage_trial/holdout_v2", "corpus"),
    ("demo/default_citation_trial/fixture", "originals"),
    ("demo/frozen_transfer/prose", "originals"),
    ("demo/frozen_transfer/tables", "originals"),
]


def norm(s):
    return " ".join(s.split()).casefold()


def labels(e, q):
    yes = np.zeros(len(e.atoms))
    for f in q["facts"]:
        for bundle in [f["evidence"]] + f.get("alternatives", []):
            for r in bundle:
                doc = r["document"]
                quote = norm(r.get("quote", ""))
                for k in e.by_doc.get(doc, []):
                    a = e.atoms[k]
                    t = norm(a.text)
                    if "start_line" in r:
                        if r["start_line"] <= a.line <= r["end_line"] and (not quote or t in quote or quote in t):
                            yes[k] = 1
                    elif quote and (quote in t or t in quote):
                        yes[k] = 1
    return yes


def fit(examples, width):
    # Balance positives/negatives inside each question. L2 regularization and no genre/identity features.
    x = np.concatenate([r[0][:, :width] for r in examples])
    y = np.concatenate([r[1] for r in examples])
    w = np.concatenate(
        [np.where(r[1], 0.5 / max(1, r[1].sum()), 0.5 / max(1, len(r[1]) - r[1].sum())) for r in examples]
    ) / len(examples)
    weights = np.zeros(width)
    intercept = 0.0
    for _ in range(450):
        z = np.clip(x @ weights + intercept, -35, 35)
        residual = (1 / (1 + np.exp(-z)) - y) * w
        weights -= 1.4 * (x.T @ residual + 0.008 * weights)
        intercept -= 1.4 * sum(residual)
    return {"features": list(FEATURES[:width]), "coef": weights.tolist(), "intercept": float(intercept)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--include-primary", action="store_true")
    a = p.parse_args()
    examples = []
    inc = HISTORY + ([("demo/library_transfer/fixture", "corpus")] if a.include_primary else [])
    with DenseEncoder() as enc:
        for folder, sub in inc:
            root = Path(folder)
            e = Engine(root / sub, enc)
            f = Fusion(e)
            count = 0
            try:
                for q in json.loads((root / "gold.json").read_bytes()):
                    x, _ = f.features(q["question"])
                    y = labels(e, q)
                    if not y.any():
                        continue
                    # Include hard negatives from any retrieval channel, plus an even sample of the remainder.
                    ix = np.flatnonzero((np.max(x[:, [0, 1, 2, 3, 8]], axis=1) > 0.16) | (y > 0))
                    left = np.setdiff1d(np.arange(len(y)), ix)
                    ix = np.unique(np.r_[ix, left[:: max(1, len(left) // 50)]])
                    examples.append((x[ix], y[ix], folder))
                    count += 1
            finally:
                f.close()
                e.close()
            print(folder, count, "labeled questions", flush=True)
    results = {
        "libraries": inc,
        "questionCount": len(examples),
        "fitCodeSHA256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    for k, n in [("raw", RAW_COUNT), ("structure", len(FEATURES))]:
        results[k] = fit(examples, n)
        scores = {}
        for lib, _ in inc:
            train = [r for r in examples if r[2] != lib]
            test = [r for r in examples if r[2] == lib]
            m = fit(train, n)
            hits = []
            for x, y, _ in test:
                ix = np.argsort(-(x[:, :n] @ m["coef"]), kind="stable")[:8]
                hits.append(float(y[ix].sum() / y.sum()))
            scores[lib] = round(float(np.mean(hits)), 3)
        results[k]["leaveLibraryOutRecallAtEight"] = scores
    a.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
