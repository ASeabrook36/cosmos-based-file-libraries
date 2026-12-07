"""Historical development test of dense passage diversity versus source-section-aware diversity."""

from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.allocator.history import STUDIES, Original
from demo.library_transfer.reader import DenseEncoder, Engine

from . import study


def diversify(rank, vectors, units, weight, use_hierarchy):
    shortlist = list(rank[:80])
    if len(shortlist) < 2:
        return list(rank)
    vec = vectors[shortlist]
    similarity = np.maximum(vec @ vec.T, 0)
    if use_hierarchy:
        # Near-duplicates inside an authored section compete more strongly than similar claims in different sources.
        family = [(units[i].doc, units[i].section) for i in shortlist]
        similarity *= np.array([[1.0 if a == b else 0.45 for b in family] for a in family])
    relevance = 12 / (12 + np.arange(len(shortlist)))
    selected = np.zeros(len(shortlist), dtype=bool)
    redundancy = np.zeros_like(relevance)
    output = []
    while len(output) < min(35, len(shortlist)):
        scores = weight * relevance - (1 - weight) * redundancy
        scores[selected] = -np.inf
        next_i = int(np.argmax(scores))
        output.append(shortlist[next_i])
        selected[next_i] = True
        redundancy = np.maximum(redundancy, similarity[next_i])
    chosen = set(output)
    return [*output, *[i for i in shortlist if i not in chosen], *rank[len(shortlist) :]]


def representations(e, question):
    vector = e.encoder.encode([question], cache=False)[0]
    raw, flat = e._direct(question, vector)
    hierarchy = e._structured(question, vector, raw)
    for stem, rank, units, index in (
        ("flat", flat, e.flat, e.flat_index),
        ("structure", hierarchy, e.units, e.unit_index),
    ):
        plans = {"baseline": rank}
        for mode, inside in (("dense", False), ("section", True)):
            for w in (0.60, 0.75, 0.90):
                name = f"{mode}-{w:.2f}"
                plans[name] = diversify(rank, index.vectors, units, w, inside)
        for label, order in plans.items():
            groups = []
            for pos, i in enumerate(order):
                u = units[i]
                if stem == "structure":
                    head = e.sections[u.doc, u.section][0]
                    titles = [head] if pos < 2 and e.atoms[head].head else []
                    deps = sorted({e.dependencies[k] for k in u.keys if k in e.dependencies})
                    groups.append(titles + deps + list(u.keys))
                else:
                    groups.append(u.keys)
            yield stem + "/" + label, groups


def evaluate():
    results = []
    for name, sub in STUDIES.items():
        folder = study.ROOT / "demo" / name
        with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
            e = Engine(folder / sub, enc)
            try:
                originals = {doc: Original(lines) for doc, lines in e.lines.items()}
                for q in study.read(folder / "gold.json"):
                    facts = [
                        [(v["document"], originals[v["document"]].matches(v)) for v in fact["evidence"]]
                        for fact in q["facts"]
                    ]
                    for arm, groups in representations(e, q["question"]):
                        for cap in (600, 900):
                            p = e._pack(groups, cap)
                            by_doc = defaultdict(list)
                            for s in p["sources"]:
                                by_doc[s["document"]].append(s)
                            flags = [all(originals[d].included(offsets, by_doc[d]) for d, offsets in f) for f in facts]
                            results.append(
                                dict(
                                    panel=name,
                                    id=q["id"],
                                    arm=arm,
                                    cap=cap,
                                    allEvidence=all(flags),
                                    facts=sum(flags),
                                    tokens=p["tokens"],
                                )
                            )
            finally:
                e.close()
    totals = defaultdict(list)
    for r in results:
        totals[f"{r['arm']}/{r['cap']}"].append(r)
    summary = {
        k: {
            "complete": sum(q["allEvidence"] for q in v),
            "queries": len(v),
            "facts": sum(q["facts"] for q in v),
            "meanTokens": round(mean(q["tokens"] for q in v), 1),
            "perPanel": {p: sum(q["allEvidence"] for q in v if q["panel"] == p) for p in STUDIES},
        }
        for k, v in totals.items()
    }
    path = study.RECORDS / "diversity-development.json"
    study.write_once(
        path,
        {
            "scope": (
                "Exploratory historical source-exposure test. The first ranked unit is protected. "
                "Diversify the next 34 positions out of the top 80 candidates using relevance and "
                "maximum dense similarity to selected units. The section-aware variant reduces the "
                "redundancy penalty across distinct authored regions. Compare equally diversified flat "
                "and structural rankings, with identical source formatting and token caps."
            ),
            "summary": summary,
            "rows": results,
        },
    )
    print(path)


if __name__ == "__main__":
    evaluate()
