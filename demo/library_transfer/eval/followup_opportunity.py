"""Bound one additional original-source read after a strong raw passage search on the mixed libraries."""

import argparse
from collections import Counter
from functools import lru_cache
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reinvest import EvidenceExpansion
from demo.library_transfer.reinvest.engine import locator

from . import study
from .interactive_tools import handle


def run(panel):
    stage = study.root_for("raw-" + panel)
    d, frozen = study.verify_seal(stage)
    fixture = study.ROOT / d["fixture"]
    gold = study.read(fixture / "gold.json")
    curve = {q["id"]: q["arms"] for q in study.read(stage / "passage-source-budget-curve.json")["perQuestion"]}
    rows = []
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        e = Engine(fixture / "corpus", enc)
        try:
            addresses = EvidenceExpansion(e).keys

            @lru_cache(maxsize=4096)
            def section(doc, n, cap):
                return e.open_section(doc, n, e.digests[doc], cap)

            @lru_cache(maxsize=2048)
            def window(doc, n, cap):
                return handle(e, {"arm": "flat", "tool": "read_source", "args": {"document": doc, "line": n}}, cap)

            for q in gold:
                qid = q["id"]
                seed = frozen[qid]["raw_multiscale"]
                seed_keys = {locator(s) for s in seed["sources"]}
                known_docs = {s["document"] for s in seed["sources"]}
                visible_lines = list(dict.fromkeys((s["document"], s["start_line"]) for s in seed["sources"]))
                visible_sections = {(e.atoms[addresses[k]].doc, e.atoms[addresses[k]].section) for k in seed_keys}
                opened = analysis.packet_result(q, seed, e.lines)["wholeWitnessesExposed"]
                query_vector = enc.encode([q["question"]], cache=False)[0]
                ranking = e.sec_index.scores(q["question"], query_vector)
                for cap in (300, 900):
                    options = {}
                    for typ, candidates, fn in (
                        ("visibleLine", visible_lines, window),
                        ("visibleSection", sorted(visible_sections), section),
                        ("anySectionInVisibleFile", [k for k in e.sec_list if k[0] in known_docs], section),
                    ):
                        chosen = None
                        chosen_score = -1.0
                        any_win = opened
                        winning = None
                        for doc, n in candidates:
                            follow = fn(doc, n, cap)
                            added = [s for s in follow["sources"] if locator(s) not in seed_keys]
                            count = len(follow["sources"])
                            if not added:
                                continue
                            new = analysis.packet_result(q, {"sources": seed["sources"] + added}, e.lines)
                            hit = new["wholeWitnessesExposed"]
                            if hit and (winning is None or follow["tokens"] < winning["tokens"]):
                                winning = dict(document=doc, locator=n, tokens=follow["tokens"])
                            any_win |= hit
                            if typ == "visibleLine":
                                # The ordinary operation can open a line from the highest-ranked visible passage.
                                score = 1 / (1 + candidates.index((doc, n)))
                            else:
                                # The source selector can inspect precomputed section ranks and source overlap.
                                score = ranking[e.sec_pos[doc, n]] * (len(added) / count)
                            if score > chosen_score:
                                chosen_score = score
                                chosen = dict(document=doc, locator=n, tokens=follow["tokens"], allEvidence=hit)
                        options[typ] = dict(
                            candidates=len(candidates),
                            anyCouldSucceed=any_win,
                            leastCostSuccess=winning,
                            deterministic=chosen,
                            deterministicSuccess=(chosen["allEvidence"] if chosen else opened),
                        )
                    rows.append(
                        dict(
                            id=qid,
                            genre=q["genre"],
                            seed=opened,
                            maxExtra=cap,
                            seedTokens=seed["tokens"],
                            singleLargerPacket=curve[qid]["raw_multiscale"][str(900 + cap)]["allEvidence"],
                            options=options,
                        )
                    )
        finally:
            e.close()
    totals = {}
    for cap in (300, 900):
        selected = [q for q in rows if q["maxExtra"] == cap]
        summary = {}
        for name in selected[0]["options"]:
            options = [q["options"][name] for q in selected]
            summary[name] = {
                "reachableWithOracleChoice": sum(v["anyCouldSucceed"] for v in options),
                "completeUsingDeterministicChoice": sum(v["deterministicSuccess"] for v in options),
                "meanExtraTokensUsedByDeterministicChoice": round(
                    mean(v["deterministic"]["tokens"] if v["deterministic"] else 0 for v in options), 1
                ),
                "distinctSuccessfulFilesForNewKeyCoverage": len(
                    {
                        q["options"][name]["leastCostSuccess"]["document"]
                        for q in selected
                        if not q["seed"] and q["options"][name]["leastCostSuccess"]
                    }
                ),
            }
        totals[cap] = {
            "questions": len(selected),
            "initialComplete": sum(q["seed"] for q in selected),
            "singleLargerGlobalPacketComplete": sum(q["singleLargerPacket"] for q in selected),
            "operations": summary,
            "originalMissingByFamily": dict(Counter(q["genre"] for q in selected if not q["seed"])),
        }
    out = stage / "followup-source-opportunity.json"
    study.write_once(
        out,
        {
            "scope": (
                "Exploratory original-source availability only. Each question starts with its exact frozen 900-token "
                "raw multiscale packet and can obtain one further 300- or 900-token read. Witnesses from the opening "
                "and further read are combined. A visible-line read uses the existing native MCP window tool. "
                "A section read uses the frozen engine's original-revision section opener from the beginning "
                "of the section. The oracle chooses the best one allowed real read by reference-key evidence. "
                "The deterministic choices use either the first visible passage line with novel source text "
                "or original hybrid section rank times fraction of not-yet-delivered fragments. Opening a "
                "previously unseen section of an already visible file "
                "presumes its outline is available. Neither measure is an actual native answer."
            ),
            "byExtraBudget": totals,
            "rows": rows,
        },
    )
    print(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "unscoped"))
    run(p.parse_args().panel)
