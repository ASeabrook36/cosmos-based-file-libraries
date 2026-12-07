"""Compare global and within-file follow-up ranking after the first half of a source packet has been filled."""

import argparse
import itertools
from collections import defaultdict
from contextlib import ExitStack
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reinvest import EvidenceExpansion
from demo.library_transfer.reinvest.engine import locator
from demo.library_transfer.scoped.reader import ScopedLibrary

from . import study


def lanes(groups):
    return [g for stanza in itertools.zip_longest(*groups) for g in stanza if g is not None]


def run(panel):
    parent = study.root_for("raw-" + panel)
    d, snapshots = study.verify_seal(parent)
    f = study.ROOT / d["fixture"]
    gold = study.read(f / "gold.json")
    results = []
    with ExitStack() as resources:
        enc = resources.enter_context(DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite"))
        lib = ScopedLibrary(f / "corpus", enc, {})
        resources.callback(lib.close)
        engine = lib.global_index
        allocator = EvidenceExpansion(engine)
        raw = RawReader(engine)
        resources.callback(raw.close)
        locals_by_doc = {}
        for q in gold:
            text, qid = q["question"], q["id"]
            _, plans = allocator.plans(text, raw)
            full = plans["raw_multiscale"]
            base = engine._pack(full, 900)
            assert base["text"] == snapshots[qid]["raw_multiscale"]["text"]
            prefix = engine._pack(full, 450)
            prefix_keys = [allocator.keys[locator(s)] for s in prefix["sources"]]
            prefix_docs = list(dict.fromkeys(s["document"] for s in prefix["sources"]))[:3]
            proof_docs = list(dict.fromkeys(s["document"] for fact in q["facts"] for s in fact["evidence"]))
            assert proof_docs
            possible = sorted(set(prefix_docs) | set(proof_docs))
            local_plans = {}
            for doc in possible:
                if doc not in locals_by_doc:
                    en = lib.get_engine(doc)
                    rr = RawReader(en)
                    resources.callback(rr.close)
                    xx = EvidenceExpansion(en)
                    mapping = {k: allocator.keys[locator(s)] for k, s in enumerate(xx.sources)}
                    locals_by_doc[doc] = xx, rr, mapping
                xx, rr, mapping = locals_by_doc[doc]
                _, pp = xx.plans(text, rr)
                local_plans[doc] = {
                    name: [[mapping[k] for k in keys] for keys in groups]
                    for name, groups in pp.items()
                    if name in ("raw_multiscale", "structure")
                }
            views = {"raw_multiscale": base, "preserve450Global": engine._pack([prefix_keys, *full], 900)}
            for source_name, docset in (("inferred", prefix_docs), ("oracleReference", proof_docs)):
                global_lanes = [[keys for keys in full if engine.atoms[keys[0]].doc == doc] for doc in docset]
                selections = {
                    "GlobalRanks": lanes(global_lanes),
                    "LocalMultiscale": lanes([local_plans[doc]["raw_multiscale"] for doc in docset]),
                    "LocalStructure": lanes([local_plans[doc]["structure"] for doc in docset]),
                }
                for condition, supplements in selections.items():
                    views[source_name + condition] = engine._pack([prefix_keys, *supplements, *full], 900)
                    if source_name == "oracleReference":
                        views[source_name + condition + "All900"] = engine._pack(supplements, 900)
            values = {}
            original_keys = {locator(s) for s in prefix["sources"]}
            for condition, packet in views.items():
                if condition not in ("raw_multiscale",) and not condition.endswith("All900"):
                    assert original_keys <= {locator(s) for s in packet["sources"]}
                visible = analysis.packet_result(q, packet, engine.lines)
                values[condition] = {
                    "allEvidence": visible["wholeWitnessesExposed"],
                    "allDocuments": visible["keyedDocumentsExposed"],
                    "tokens": packet["tokens"],
                }
            results.append(
                dict(id=qid, genre=q["genre"], inferred=prefix_docs, canonicalReference=proof_docs, views=values)
            )
    stats = defaultdict(list)
    for q in results:
        for name, v in q["views"].items():
            stats[name].append(v)
    dest = parent / "inferred-document-scopes.json"
    study.write_once(
        dest,
        {
            "scope": (
                "Post-hoc source-only diagnosis. Preserve the original global multiscale results at 450 tokens. "
                "Fill the packet up to 900 from the first three unique files in the initial results, in round-robin "
                "order. Compare filtering the original ranks to a complete within-file hybrid search with the "
                "identical question. The oracleReference arms read the canonical gold document names for offline "
                "diagnosis only. The All900 variants use all 900 tokens inside the oracle's known files."
            ),
            "queries": len(results),
            "allCanonicalFilesInInitialTopThree": sum(
                set(r["canonicalReference"]) <= set(r["inferred"]) for r in results
            ),
            "summary": {
                a: {
                    "allEvidence": sum(x["allEvidence"] for x in xs),
                    "allDocuments": sum(x["allDocuments"] for x in xs),
                    "meanTokens": round(mean(x["tokens"] for x in xs), 1),
                }
                for a, xs in stats.items()
            },
            "rows": results,
        },
    )
    print(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "unscoped"))
    run(p.parse_args().panel)
