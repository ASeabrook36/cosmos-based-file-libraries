"""Measure whether all keyed original evidence is reachable at increasing depths in each frozen independent ranking."""

import argparse
import json
from pathlib import Path

import numpy as np

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary

DEPTHS = (1, 3, 5, 10, 20, 50)


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for k in ("fixture", "questions", "out"):
        c.add_argument("--" + k, type=Path, required=True)
    c.add_argument("--cache", type=Path)
    a = c.parse_args()
    gold = {q["id"]: q for q in json.loads((a.fixture / "gold.json").read_bytes())}
    titles = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    rows = []
    with DenseEncoder(a.cache) as enc:
        lib = ScopedLibrary(a.fixture / "corpus", enc, titles)
        raw = {}
        try:
            for q in json.loads(a.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Expected neutral question")
                scope = lib.resolver.resolve(q["question"])
                e = lib.get_engine(scope.document)
                if scope.document not in raw:
                    raw[scope.document] = RawReader(e)
                control = raw[scope.document]
                v = enc.encode([scope.query], cache=False)[0]
                orig, order = e._direct(scope.query, v)
                structs = e._structured(scope.query, v, orig)
                wide = control.wide_index.scores(scope.query, v)
                views = {
                    "flat": [e.flat[i].keys for i in order[:50]],
                    "wide": [control.wide[i].keys for i in np.argsort(-wide, kind="stable")[:50]],
                    "multiscale": control._multiscale(scope.query, v, wide)[:50],
                    "structure": [
                        [
                            *dict.fromkeys(e.dependencies[k] for k in e.units[i].keys if k in e.dependencies),
                            *e.units[i].keys,
                        ]
                        for i in structs[:50]
                    ],
                }
                row = {}
                for name, groups in views.items():
                    ys = []
                    for k in DEPTHS:
                        keys = sorted({i for group in groups[:k] for i in group})
                        sources = [e._source(i) for i in keys]
                        score = packet_result(gold[q["id"]], {"sources": sources}, e.lines)
                        ys.append(score.get("wholeWitnessesExposed"))
                    row[name] = ys
                rows.append({"id": q["id"], "genre": gold[q["id"]]["genre"], "coverage": row})
            report = {}
            for name in rows[0]["coverage"]:
                rs = [r["coverage"][name] for r in rows]
                report[name] = [
                    {
                        "depth": k,
                        "fullyExposed": sum(bool(v[j]) for v in rs),
                        "eligible": sum(v[j] is not None for v in rs),
                    }
                    for j, k in enumerate(DEPTHS)
                ]
            a.out.write_text(json.dumps({"rankings": report, "questions": rows}, indent=2) + "\n")
        finally:
            for x in raw.values():
                x.close()
            lib.close()


if __name__ == "__main__":
    main()
