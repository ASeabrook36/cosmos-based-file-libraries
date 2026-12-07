"""Diagnose structural and raw passage coverage over the same answer-token limits, without new model calls."""

import argparse
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reinvest import EvidenceExpansion
from demo.library_transfer.scoped.reader import ScopedLibrary

from . import study
from .raw_prepare import PANELS

BUDGETS = (300, 600, 900, 1200, 1800, 3000, 6000)


def run(panel):
    path = study.root_for("raw-" + panel)
    design, frozen = study.verify_seal(path)
    fixture = study.ROOT / design["fixture"]
    gold = study.read(fixture / "gold.json")
    results = []
    totals = defaultdict(list)
    scope = library = None
    indexes = {}
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        try:
            if panel == "external-b-scoped":
                scope = ScopedLibrary(fixture / "corpus", enc, study.read(fixture / "provenance.json")["files"])
            else:
                library = Engine(fixture / "corpus", enc)
            for q in gold:
                qid, query = q["id"], q["question"]
                if scope:
                    route = scope.resolver.resolve(query)
                    doc, query = route.document, route.query
                    engine = scope.get_engine(doc)
                else:
                    doc, engine = None, library
                if doc not in indexes:
                    indexes[doc] = RawReader(engine), EvidenceExpansion(engine)
                raw, expander = indexes[doc]
                _, plans = expander.plans(query, raw)
                arms = {}
                for arm, plan in plans.items():
                    curves = {}
                    for budget in BUDGETS:
                        p = engine._pack(plan, budget)
                        if budget == 900:
                            assert p["text"] == frozen[qid][arm]["text"] and p["sources"] == frozen[qid][arm]["sources"]
                        result = analysis.packet_result(q, p, engine.lines)
                        if result:
                            record = dict(
                                tokens=p["tokens"],
                                requiredDocuments=result["keyedDocumentsExposed"],
                                allEvidence=result["wholeWitnessesExposed"],
                            )
                            totals[arm, budget].append(record)
                            curves[budget] = record
                    arms[arm] = curves
                if any(arms.values()):
                    results.append({"id": qid, "genre": q["genre"], "arms": arms})
        finally:
            for raw, _ in indexes.values():
                raw.close()
            if scope:
                scope.close()
            if library:
                library.close()
    summary = {
        f"{arm}/{cap}": {
            "keyedQuestions": len(v),
            "allRequiredDocuments": sum(i["requiredDocuments"] for i in v),
            "allEvidence": sum(i["allEvidence"] for i in v),
            "meanActualTokens": round(mean(i["tokens"] for i in v), 1),
        }
        for (arm, cap), v in totals.items()
    }
    combos = {}
    for cap in BUDGETS:
        buckets = defaultdict(list)
        for q in results:
            first = q["arms"]["structure"][cap]["allEvidence"]
            other = q["arms"]["raw_multiscale"][cap]["allEvidence"]
            label = (
                "both" if first and other else "structureOnly" if first else "multiscaleOnly" if other else "neither"
            )
            buckets[label].append(q["id"])
        combos[cap] = dict(buckets)
    result = {
        "panel": panel,
        "freezeSHA256": study.filehash(path / "freeze.json"),
        "scope": (
            "Exploratory source-token sensitivity using frozen candidate ranking. Keep query, source index and "
            "exact native source serialization constant. Verify every 900-token result against the sealed native "
            "trial. The other limits measure keyed source exposure only. A source outside an upstream key can "
            "sometimes also support a correct answer."
        ),
        "summary": summary,
        "structureVersusRawMultiscale": combos,
        "perQuestion": results,
    }
    out = path / "passage-source-budget-curve.json"
    study.write_once(out, result)
    print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=PANELS)
    run(parser.parse_args().panel)
