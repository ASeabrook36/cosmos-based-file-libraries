"""Test source gains at the exact seed length with either raw or structural supplemental candidates."""

import argparse
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reinvest import EvidenceExpansion
from demo.library_transfer.reinvest.engine import locator
from demo.library_transfer.scoped.reader import ScopedLibrary

from . import study
from .append_finance import audit_packet, load_rows
from .append_prepare import PANELS
from .compact_outcomes import validate_labels


def summarize(rows):
    totals = {}
    for strategy in rows[0]["views"]:
        items = [r["views"][strategy] for r in rows]
        keyed = [a for a in items if a["allKeyedEvidence"] is not None]
        totals[strategy] = {
            "queries": len(items),
            "keyedQueries": len(keyed),
            "allKeyedEvidence": sum(a["allKeyedEvidence"] for a in keyed),
            "meanTokens": round(mean(a["tokens"] for a in items), 2),
            "queriesWithNewSource": sum(a["newSlices"] > 0 for a in items),
            "meanNewSlices": round(mean(a["newSlices"] for a in items), 2),
            "visibleFinanceRows": sum(a["financeRows"] for a in items),
            "financeRowsMissingColumns": sum(a["rowsMissingColumns"] for a in items),
            "financeRowsMissingContext": sum(a["rowsMissingContext"] for a in items),
            "samePromptAs900": sum(a["sameAs900"] for a in items),
        }
    return totals


def run(panel, path):
    stage = study.root_for("append-" + panel)
    design, _ = study.verify_seal(stage)
    packets = study.read(stage / "reader-packets.json")
    base = study.ROOT / design["fixture"]
    corpus = base / "corpus"
    gold = {r["id"]: r for r in study.read(base / "gold.json")}
    financial_rows, financial_files = load_rows(panel, corpus)
    results = defaultdict(list)
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        scope = None
        global_engine = None
        indexes = {}
        try:
            if panel == "external-c-scoped":
                scope = ScopedLibrary(corpus, enc, study.read(base / "provenance.json")["files"])
            else:
                global_engine = Engine(corpus, enc)
            for experiment in packets:
                qid, query = experiment["id"], experiment["question"]
                if scope:
                    found = scope.resolver.resolve(query)
                    doc, query = found.document, found.query
                    e = scope.get_engine(doc)
                else:
                    doc, e = None, global_engine
                if doc not in indexes:
                    indexes[doc] = RawReader(e), EvidenceExpansion(e)
                raw, allocator = indexes[doc]
                structured, plans = allocator.plans(query, raw)
                for seed_name in ("structure", "raw_multiscale"):
                    seed = experiment["arms"][seed_name]
                    frozen = experiment["arms"][seed_name + "_append"]
                    assert seed["searchQuery"] == query and seed["resolvedDocument"] == doc
                    original = {locator(s) for s in seed["sources"]}
                    packed = e._pack(plans[seed_name], 900)
                    assert packed["text"] == seed["text"] and packed["sources"] == seed["sources"]
                    output = dict(seed=seed)
                    for tag, groups in (("structureRank", structured), ("rawRank", plans["raw_multiscale"])):
                        for cap in (900, seed["tokens"]):
                            name = tag + ("900" if cap == 900 else "AtSeedLength")
                            v = allocator.expand_append(seed, groups, cap) if cap >= 48 else seed
                            validate_labels(v, e.lines)
                            assert v["tokens"] <= cap and original <= {locator(s) for s in v["sources"]}
                            if cap == 900 and tag == "structureRank":
                                assert v["text"] == frozen["text"] and v["sources"] == frozen["sources"]
                            output[name] = v
                            if seed["tokens"] == 900:
                                output[tag + "AtSeedLength"] = v
                    views = {}
                    for label, v in output.items():
                        finance = audit_packet(v, financial_rows, financial_files)
                        keyed = analysis.packet_result(gold[qid], v, e.lines).get("wholeWitnessesExposed")
                        views[label] = {
                            "tokens": v["tokens"],
                            "newSlices": len({locator(s) for s in v["sources"]} - original),
                            "allKeyedEvidence": keyed,
                            "financeRows": len(finance),
                            "rowsMissingColumns": sum(not r["columnsComplete"] for r in finance.values()),
                            "rowsMissingContext": sum(not r["contextComplete"] for r in finance.values()),
                            "sameAs900": v["text"] == frozen["text"],
                            "packetSHA256": study.qc.digest(v["text"].encode()),
                        }
                    assert not views["seed"]["allKeyedEvidence"] or all(v["allKeyedEvidence"] for v in views.values())
                    results[seed_name].append({"id": qid, "genre": gold[qid]["genre"], "views": views})
        finally:
            for raw, _ in indexes.values():
                raw.close()
            if scope:
                scope.close()
            if global_engine:
                global_engine.close()
    study.write_once(
        path,
        {
            "method": (
                "Post-hoc mechanical controls only. Start from each exact sealed native seed. Supplemental "
                "candidate ranking is either frozen structure or fixed 125/425 multiscale raw, using identical "
                "source-preserving allocation, header handling and formatting. Compare common 900-token and "
                "per-question seed-length caps. Gold is read only for scoring final source exposures. "
                "Shares frozen 900-token native prompts only where packet digests match."
            ),
            "summary": {k: summarize(v) for k, v in results.items()},
            "perQuery": dict(results),
        },
    )
    print(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    opts = p.parse_args()
    run(opts.panel, study.root_for("append-" + opts.panel) / "append-strict-controls.json")
