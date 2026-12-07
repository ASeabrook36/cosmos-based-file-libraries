"""Compare fully supported answers, source exposure, and selector plus answer plus ingest cost."""

import argparse
import math
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.costs import charge
from demo.library_transfer.eval import study

from .trial import ARMS


def aggregate(panel, strong=False):
    out = study.root_for("menu-" + panel)
    design, views = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    lines = {
        p.relative_to(fixture / "corpus").as_posix(): p.read_text().splitlines()
        for p in (fixture / "corpus").rglob("*.md")
    }
    sels = {(r["id"], r["mode"]): r for r in study.read(out / "selections.json")}
    parent = study.root_for(panel)
    _, parent_views = study.verify_seal(parent)
    sources = [(parent, parent_views, ["flat", "nearby", "structure"]), (out, views, ARMS)]
    if strong:
        raw = study.root_for("raw-" + panel)
        _, raw_views = study.verify_seal(raw)
        sources.append((raw, raw_views, ["raw425", "raw425_neighbor", "raw_multiscale"]))
    lookup = {}
    data = defaultdict(dict)
    exposure = defaultdict(dict)
    for base, packets, names in sources:
        native = {(a["tier"], a["id"], a["arm"]): a for a in study.read(base / "answers.json")}
        for p in study.read(base / "reader-packets.json"):
            for name in names:
                if name in p["arms"] and "retrievalMs" in p["arms"][name]:
                    lookup[p["id"], name] = p["arms"][name]["retrievalMs"]
        for r in study.read(base / "reviews.json")["rows"]:
            t, q, arm = r["tier"], r["id"], r["arm"]
            if arm not in names:
                continue
            a = native[t, q, arm]
            packet = packets[q][arm]
            if arm in data[t, q]:
                assert data[t, q][arm]["thread"] == a["thread"] and data[t, q][arm]["caseId"] == r["caseId"]
                continue
            mode = {"menu_notes": "description", "menu_preview": "preview"}.get(arm)
            sel = sels[q, mode] if mode else None
            met = a["usage"]
            select_use = sel["usage"] if sel else {}
            array = {
                k: met.get(k, 0) + select_use.get(k, 0)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
            }
            evidence = analysis.packet_result(gold[q], packet, lines).get("wholeWitnessesExposed")
            exposure[arm][q] = evidence
            observed = a.get("observedAnswerWallMs")
            if observed is not None:
                observed += lookup[q, arm]
                if sel:
                    selector_wall = sel["selectorAndDispatchWallMs"]
                    observed = None if selector_wall is None else observed + selector_wall - sel["localBatchOpenMs"]
            data[t, q][arm] = {
                **r,
                "thread": a["thread"],
                "genre": gold[q]["genre"],
                "sourceTokens": packet["tokens"],
                "applicationPromptTokens": study.native.tokens(
                    study.native.prompt(packets[q]["question"], packet["text"])
                )
                + (sel["selectorPromptTokens"] if sel else 0),
                "summedObservedWallMs": observed,
                "menuTokens": sel["menuTokens"] if sel else 0,
                "selectorProvider": select_use.get("input_tokens", 0) + select_use.get("output_tokens", 0),
                "answerProvider": met["input_tokens"] + met["output_tokens"],
                "wholeUsage": array,
                "selectorMs": sel["modelMs"] if sel else 0,
                "answerMs": a["elapsedMs"],
                "lookupMs": lookup[q, arm],
                "answersWithNoOpenedSource": not bool(packet["sources"]),
            }
    clusters = {q: q for q in gold}
    totals = {}
    for t in study.native.MODELS:
        for arm in sorted(exposure):
            rs = [g[arm] for (ti, _), g in data.items() if ti == t]
            observed_seconds = [r["summedObservedWallMs"] / 1000 for r in rs if r["summedObservedWallMs"] is not None]
            totals[t + "/" + arm] = {
                "queries": len(rs),
                "correct": sum(r["correct"] for r in rs),
                "supported": sum(r["supported"] for r in rs),
                "meanOriginalEvidenceTokens": round(mean(r["sourceTokens"] for r in rs), 1),
                "meanApplicationPromptTokensAcrossTurns": round(mean(r["applicationPromptTokens"] for r in rs), 1),
                "meanMenuTokensForSelector": round(mean(r["menuTokens"] for r in rs), 1),
                "meanSelectorProviderTokens": round(mean(r["selectorProvider"] for r in rs), 1),
                "meanAnswerProviderTokens": round(mean(r["answerProvider"] for r in rs), 1),
                "meanWholeProviderTokens": round(mean(r["selectorProvider"] + r["answerProvider"] for r in rs), 1),
                "meanWholeCachedInput": round(mean(r["wholeUsage"]["cached_input_tokens"] for r in rs), 1),
                "meanWholeUncachedInput": round(
                    mean(r["wholeUsage"]["input_tokens"] - r["wholeUsage"]["cached_input_tokens"] for r in rs), 1
                ),
                "meanWholeOutput": round(mean(r["wholeUsage"]["output_tokens"] for r in rs), 1),
                "medianNativeSeconds": round(median((r["selectorMs"] + r["answerMs"]) / 1000 for r in rs), 2),
                "guardInclusiveSequentialWallObservations": len(observed_seconds),
                "medianGuardInclusiveSequentialSeconds": round(median(observed_seconds), 2)
                if observed_seconds
                else None,
                "medianLookupAndOpenMs": round(median(r["lookupMs"] for r in rs), 2),
                "medianSequentialModelAndRetrievalSeconds": round(
                    median((r["selectorMs"] + r["answerMs"] + r["lookupMs"]) / 1000 for r in rs), 2
                ),
                "noSources": sum(r["answersWithNoOpenedSource"] for r in rs),
            }
    checks = [("menu_preview", "menu_notes"), ("menu_rank", "menu_notes"), ("menu_rank", "menu_preview")]
    for a in ARMS[1:]:
        checks.extend((b, a) for b in ("flat", "nearby", "structure"))
        if strong:
            checks.extend((b, a) for b in ("raw425", "raw425_neighbor", "raw_multiscale"))
    use = study.read(out / "menu-provenance.json")
    matches = [p for p in study.RECORDS.glob("*ingest/records.json") if study.filehash(p) == use["catalogueSHA256"]]
    assert matches
    compiler = matches[0].parent
    intake = study.read(compiler / "usage.json")
    amortize = {}
    for t in study.native.MODELS:
        for arm in ARMS[1:]:
            for base in ("flat", "raw_multiscale") if strong else ("flat",):
                for cache, output in ((1, 1), (0.1, 5)):
                    saved = mean(
                        charge(v[base]["wholeUsage"], cache, output) - charge(v[arm]["wholeUsage"], cache, output)
                        for (ti, _), v in data.items()
                        if ti == t
                    )
                    before = sum(charge(x["usage"], cache, output) for x in intake)
                    amortize[f"{t}/{arm}-vs-{base}/{cache}/{output}"] = {
                        "illustrativeCacheWeight": cache,
                        "illustrativeOutputWeight": output,
                        "ingestWeightedTokens": round(before),
                        "meanQueryWeightedTokensSaved": round(saved, 1),
                        "queriesToAmortize": math.ceil(before / saved) if saved > 0 else None,
                    }
    counts = {}
    for arm, x in exposure.items():
        bits = [z for z in x.values() if z is not None]
        counts[arm] = {"keyed": len(bits), "complete": sum(bits)}
    packet_pairs = [(sels[q, "preview"], sels[q, "description"]) for q in gold]
    report = {
        "panel": panel,
        "questions": len(gold),
        "documents": len(lines),
        "metrics": totals,
        "strictSourceExposure": counts,
        "paired": {a + " vs " + b: analysis.paired(data, b, a, clusters) for b, a in checks},
        "selector": {
            "actualModel": study.native.MODELS["luna"],
            "physicalSelectorCalls": len(sels),
            "forcedOpenCalls": len(sels),
            "identicalSelectionsAcrossModes": sum(
                p["view"]["selected"] == n["view"]["selected"] for p, n in packet_pairs
            ),
            "identicalOpenedTextAcrossModes": sum(p["view"]["text"] == n["view"]["text"] for p, n in packet_pairs),
            "byMode": {
                mode: {
                    "meanSelected": round(
                        mean(len(r["view"]["selected"]) for (q, m), r in sels.items() if m == mode), 2
                    ),
                    "totalRejectedIDs": sum(len(r["view"]["rejected"]) for (q, m), r in sels.items() if m == mode),
                    "meanSelectorPromptTokens": round(
                        mean(r["selectorPromptTokens"] for (q, m), r in sels.items() if m == mode), 1
                    ),
                    "observedSelectorAndDispatchWallSecondsMedian": round(
                        median(
                            r["selectorAndDispatchWallMs"] / 1000
                            for (q, m), r in sels.items()
                            if m == mode and r["selectorAndDispatchWallMs"] is not None
                        ),
                        2,
                    ),
                }
                for mode in ("preview", "description")
            },
        },
        "ingest": {
            "catalogue": str(compiler.relative_to(study.ROOT)),
            "catalogueGenerationCalls": len(intake),
            "catalogueGenerationWall": study.read(compiler / "wall.json"),
            "catalogueFileBytes": (compiler / "records.json").stat().st_size,
            "catalogueProviderTokens": {
                k: sum(z["usage"].get(k, 0) for z in intake)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens")
            },
            "additionalMenuIndexedRanges": use["indexOptions"],
            "additionalMenuRangeVectorBytes": use["indexOptions"] * 384 * 4,
            "localMenuIndexBuildMsWithSharedCache": study.read(out / "menu-timing.json")["extraMenuIndexBuildMs"],
            "amortization": amortize,
        },
        "accounting": (
            "Each menu selector is charged in full to each hypothetical single-tier answering deployment, though "
            "the experiment shared that decision across tiers. Rank-only pays the same ingestion and candidate "
            "search cost but no selector turn. Answer and selector native time comes from real attempts in "
            "different service-load waves; its sum is a sequential cost estimate, not a randomized latency effect. "
            "The mean total provider tokens include Codex context, original evidence and both model outputs. "
            "The cost weights are illustrative; no Azure or production billing units were measured."
        ),
        "reviewsSHA256": study.filehash(out / "reviews.json"),
    }
    name = "menu-strong-comparison.json" if strong else "menu-comparison.json"
    study.write_once(out / name, report)
    print(out / name)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel")
    p.add_argument("--strong", action="store_true")
    a = p.parse_args()
    aggregate(a.panel, a.strong)
