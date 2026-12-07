"""Evaluate the trained retrieval models against the previously sealed alternative source proofs."""

import argparse
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage

PANELS = {
    "u1": ("U1", "u1-base"),
    "u2": ("U2", "u2-base"),
    "unscoped": ("Authored-unscoped", "unscoped"),
    "primary": ("Primary", "primary"),
    "scoped-b": ("Published-B", "external-b-scoped"),
    "scoped-c": ("Published-C", "external-c-scoped"),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", required=True, choices=PANELS)
    a = p.parse_args()
    geometry, stage = PANELS[a.panel]
    raw = study.root_for(stage)
    out = study.RECORDS / ("rank-probes-" + a.panel)
    design, original = study.verify_seal(raw)
    proof = ProofCoverage(geometry)
    results = []
    for row in study.read(out / "views.json"):
        q = row["id"]
        base = original[q]
        assert base["question"] == row["question"]
        views = {m: base[m] for m in design["arms"]} | row["arms"]
        stats = {m: {"complete": proof.score(q, v), "tokens": v["tokens"]} for m, v in views.items()}
        results.append({"id": q, "outcomes": stats})
    summary = {}
    for arm in results[0]["outcomes"]:
        data = [v["outcomes"][arm] for v in results]
        summary[arm] = {
            "allProof": sum(v["complete"] is True for v in data),
            "scorable": sum(v["complete"] is not None for v in data),
            "meanSourceTokens": mean(v["tokens"] for v in data),
        }
    study.write_once(
        out / "source-results.json",
        {
            "summary": summary,
            "rows": results,
            "modelSHA256": study.filehash(out / "model.json"),
            "viewsSHA256": study.filehash(out / "views.json"),
        },
    )
    print(a.panel, {m: r["allProof"] for m, r in summary.items()}, flush=True)


if __name__ == "__main__":
    main()
