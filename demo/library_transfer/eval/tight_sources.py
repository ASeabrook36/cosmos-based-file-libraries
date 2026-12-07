"""Examine short first-reply budgets against small raw windows and matched structural boundaries."""

import argparse
from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer import analysis
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid, windows
from demo.library_transfer.reinvest import EvidenceExpansion
from demo.library_transfer.scoped.reader import ScopedLibrary

from . import study
from .raw_prepare import PANELS


def open_indexes(engine):
    e = engine
    data = {}
    for width, overlap in ((50, 10), (85, 17), (125, 26)):
        units = [e._unit(ids) for keys in e.by_doc.values() for ids in windows(keys, e.atoms, width, overlap)]
        data["flat" + str(width)] = units, Hybrid([e.label(u.doc) + "\n" + u.text for u in units], e.encoder)
    atoms = [e._unit([k]) for k in range(len(e.atoms))]
    for name, units in (("sourceLineFragments", atoms), ("unitBoundariesOnly", e.units)):
        data[name] = units, Hybrid([e.label(u.doc) + "\n" + u.text for u in units], e.encoder)
    return data


def run(panel):
    stage = study.root_for("raw-" + panel)
    d, _ = study.verify_seal(stage)
    fixture = study.ROOT / d["fixture"]
    gold = study.read(fixture / "gold.json")
    original = study.read(stage / "passage-source-budget-curve.json")["perQuestion"]
    verified = {q["id"]: q for q in original}
    stats = defaultdict(list)
    rows = []
    scope = library = None
    stores = {}
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        try:
            if panel == "external-b-scoped":
                scope = ScopedLibrary(fixture / "corpus", enc, study.read(fixture / "provenance.json")["files"])
            else:
                library = Engine(fixture / "corpus", enc)
            for q in gold:
                qid, query = q["id"], q["question"]
                if qid not in verified:
                    continue
                if scope:
                    r = scope.resolver.resolve(query)
                    doc, query = r.document, r.query
                    e = scope.get_engine(doc)
                else:
                    doc, e = None, library
                if doc not in stores:
                    stores[doc] = EvidenceExpansion(e), open_indexes(e)
                expander, extra = stores[doc]
                vector = enc.encode([query], cache=False)[0]
                direct, flat = e._direct(query, vector)
                plans = {
                    "structure": expander.groups(query, vector, direct),
                    "flat190": [e.flat[i].keys for i in flat],
                }
                for name, (units, index) in extra.items():
                    order = np.argsort(-index.scores(query, vector), kind="stable")
                    plans[name] = [units[i].keys for i in order]
                values = {}
                for name, plan in plans.items():
                    for cap in (300, 450, 600):
                        v = e._pack(plan, cap)
                        proof = analysis.packet_result(q, v, e.lines)
                        data = {
                            "allEvidence": proof["wholeWitnessesExposed"],
                            "allDocuments": proof["keyedDocumentsExposed"],
                            "tokens": v["tokens"],
                        }
                        if name == "structure" and cap in (300, 600):
                            ref = verified[qid]["arms"]["structure"][str(cap)]
                            assert ref["allEvidence"] == data["allEvidence"] and ref["tokens"] == data["tokens"]
                        key = name + "/" + str(cap)
                        stats[key].append(data)
                        values[key] = data
                rows.append({"id": qid, "genre": q["genre"], "views": values})
        finally:
            for _, data in stores.values():
                for _, ix in data.values():
                    ix.db.close()
            if scope:
                scope.close()
            if library:
                library.close()
    totals = {
        k: {
            "keyedQuestions": len(v),
            "allEvidence": sum(x["allEvidence"] for x in v),
            "allDocuments": sum(x["allDocuments"] for x in v),
            "meanActualTokens": round(mean(x["tokens"] for x in v), 1),
        }
        for k, v in stats.items()
    }
    output = stage / "tight-source-controls.json"
    study.write_once(
        output,
        {
            "scope": "Post-hoc exploratory source exposure. All runs use identical hybrid scoring and source labels. "
            "Compare source hierarchy with fixed narrow windows, individually scored raw source-line fragments, "
            "and the same section-based unit boundaries stripped of heading paths, parent ranks and returned labels.",
            "summary": totals,
            "perQuestion": rows,
        },
    )
    print(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    run(p.parse_args().panel)
