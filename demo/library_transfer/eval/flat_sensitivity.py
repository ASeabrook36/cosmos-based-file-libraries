"""Transfer the same five historical, fixed passage-size controls to the two cleared panels."""

import json
from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer import analysis
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid, windows

from . import study

SIZES = ((85, 16), (125, 26), (190, 40), (280, 56), (425, 85))


def panel(name):
    sf = study.root_for(name)
    design, base = study.verify_seal(sf)
    _, compact = study.verify_seal(study.root_for("compact-" + name))
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    rows = []
    with DenseEncoder("/private/tmp/fli-ingest-confirmation-vecs.sqlite") as encoder:
        e = Engine(fixture / "corpus", encoder)
        try:
            vectors = {qid: encoder.encode([q["question"]], cache=False)[0] for qid, q in base.items()}
            for size, overlap in SIZES:
                us = [e._unit(ids) for keys in e.by_doc.values() for ids in windows(keys, e.atoms, size, overlap)]
                ix = Hybrid([e.label(u.doc) + "\n" + u.text for u in us], encoder)
                try:
                    for qid, q in base.items():
                        ranks = np.argsort(-ix.scores(q["question"], vectors[qid]), kind="stable")
                        groups = [us[i].keys for i in ranks]
                        for arm, cap in (("full", 900), ("compact-matched", compact[qid]["compact"]["tokens"])):
                            v = e._pack(groups, cap)
                            if size == 190 and arm == "full":
                                assert q["flat"]["text"] == v["text"]
                            complete = analysis.packet_result(gold[qid], v, e.lines).get("wholeWitnessesExposed")
                            rows.append(
                                dict(
                                    id=qid,
                                    cap=arm,
                                    chunkTokens=size,
                                    overlap=overlap,
                                    evidenceTokens=v["tokens"],
                                    exactWitness=complete,
                                )
                            )
                finally:
                    ix.db.close()
        finally:
            e.close()
    comparisons = defaultdict(list)
    for r in rows:
        comparisons[(r["chunkTokens"], r["cap"])].append(r)
    summary = {}
    for (size, cap), rs in comparisons.items():
        keyed = [r["exactWitness"] for r in rs if r["exactWitness"] is not None]
        summary[f"{size}/{cap}"] = dict(
            keyed=len(keyed), allRequired=sum(keyed), meanTokens=round(mean(r["evidenceTokens"] for r in rs), 1)
        )
    return dict(summary=summary, rows=rows)


if __name__ == "__main__":
    result = {p: panel(p) for p in ("primary", "external-a")}
    study.write_once(study.RECORDS / "fixed-passage-transfer-sensitivity.json", result)
    print(json.dumps({p: r["summary"] for p, r in result.items()}))
