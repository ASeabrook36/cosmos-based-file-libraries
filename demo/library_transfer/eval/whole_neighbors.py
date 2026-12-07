"""Stress-test the ordinary neighborhood baseline using full 190-token chunks in both cleared panels."""

import json
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.reader import DenseEncoder, Engine

from . import study


def evaluate(panel):
    base = study.root_for(panel)
    design, baseline = study.verify_seal(base)
    _, compact = study.verify_seal(study.root_for("compact-" + panel))
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    results = []
    with DenseEncoder("/private/tmp/fli-ingest-confirmation-vecs.sqlite") as enc:
        e = Engine(fixture / "corpus", enc)
        try:
            for qid, q in baseline.items():
                vector = enc.encode([q["question"]], cache=False)[0]
                raw, order = e._direct(q["question"], vector)
                groups = defaultdict(list)
                for i in order:
                    hit = e.flat[i]
                    neighbors = [k for k in (i - 1, i + 1) if 0 <= k < len(e.flat) and e.flat[k].doc == hit.doc]
                    source_order = sorted({k for j in [i, *neighbors] for k in e.flat[j].keys})
                    groups["whole-window-source-order"].append(source_order)
                    ranked = sorted(neighbors, key=lambda j: -raw[j])
                    groups["whole-window-hit-first"].extend(e.flat[j].keys for j in [i, *ranked])
                    groups["whole-single-best-neighbor"].extend(e.flat[j].keys for j in [i, *ranked[:1]])
                for cap, limit in [("full", 900), ("compact-matched", compact[qid]["compact"]["tokens"])]:
                    candidates = {label: e._pack(g, limit) for label, g in groups.items()}
                    candidates["flat"] = e.packet(q["question"], "flat", limit)
                    candidates["two-nearby-fragments"] = e.packet(q["question"], "nearby", limit)
                    if cap == "full":
                        assert candidates["flat"]["text"] == q["flat"]["text"]
                        assert candidates["two-nearby-fragments"]["text"] == q["nearby"]["text"]
                    for label, v in candidates.items():
                        exposed = analysis.packet_result(gold[qid], v, e.lines).get("wholeWitnessesExposed")
                        results.append(
                            dict(id=qid, mode=label, cap=cap, sourceTokens=v["tokens"], exactWitness=exposed)
                        )
        finally:
            e.close()
    summary = {}
    for key in sorted({(r["mode"], r["cap"]) for r in results}):
        rs = [r for r in results if (r["mode"], r["cap"]) == key]
        labels = [r["exactWitness"] for r in rs if r["exactWitness"] is not None]
        summary["/".join(key)] = dict(
            n=len(labels), allRequired=sum(labels), meanTokens=round(mean(r["sourceTokens"] for r in rs), 1)
        )
    return dict(summary=summary, rows=results)


if __name__ == "__main__":
    result = {panel: evaluate(panel) for panel in ("primary", "external-a")}
    study.write_once(study.RECORDS / "whole-passage-neighbors.json", result)
    print(json.dumps({p: d["summary"] for p, d in result.items()}, indent=2))
