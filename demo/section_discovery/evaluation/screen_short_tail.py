"""Freeze unused question IDs and screen a bounded source-only section suffix before any new model generation."""

import argparse
import statistics
import time
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_native_depth import lines
from run_pilot import REPO, check_source_values
from score_pilot import TOKENIZER
from select_native_depth import build as initial_selection
from select_native_guided_depth import build as guided_selection

from fli_demo.short_tail_mcp import ShortTailServer

N = {"main": 6, "confirm": 4, "mixed": 6, "reserve": 0}
ORDER = ["version_clock", "scope_exception", "cross_document", "table_lookup", "detail_control", "missing_answer"]
EXTERNAL = {"wca": "wca/dataset", "gsa_native": "intake/native-travel", "iana": "intake/iana"}
SEED = "native-original-tail-20261203"


def verified_sources(library):
    manifest = load(library / "evaluation/manifest.json")
    assert manifest["documents"] == {p.name: digest(p.read_bytes()) for p in (library / "corpus").glob("*.md")}
    for key, file in [("goldSHA256", "gold.json"), ("questionsSHA256", "questions.json")]:
        assert manifest[key] == digest((library / "evaluation" / file).read_bytes())
    return manifest


def binding(args):
    old, guided = initial_selection(args.libraries), guided_selection(args.libraries)
    sources = {}
    for key, target in N.items():
        library = args.libraries / key
        manifest = verified_sources(library)
        prior = {q["id"] for history in [old, guided] for q in history["cohorts"][key]["selected"]}
        pool = {q["id"]: q["category"] for q in load(library / "evaluation/gold.json") if q["id"] not in prior}
        selected = []
        while len(selected) < target:
            before = len(selected)
            for category in ORDER:
                group = [
                    (digest("/".join([SEED, key, category, q]).encode()), q)
                    for q, label in pool.items()
                    if label == category and q not in selected
                ]
                if group:
                    selected.append(min(group)[1])
                if len(selected) == target:
                    break
            assert len(selected) > before
        sources[key] = {
            "documents": manifest["documents"],
            "goldSHA256": manifest["goldSHA256"],
            "eligible": sorted(pool),
            "selected": selected,
        }
    external = {}
    for key, folder in EXTERNAL.items():
        manifest = verified_sources(args.private / folder)
        external[key] = {
            "documents": manifest["documents"],
            "goldSHA256": manifest["goldSHA256"],
            "questionsSHA256": manifest["questionsSHA256"],
        }
    assert sum(len(s["eligible"]) for s in sources.values()) == 36
    assert sum(len(s["selected"]) for s in sources.values()) == 16
    files = [
        Path(__file__),
        REPO / "demo/source_context/short-tail-protocol.md",
        REPO / "src/fli_demo/short_tail_mcp.py",
        REPO / "src/fli_demo/file_library_mcp.py",
    ]
    return {
        "seed": SEED,
        "sources": sources,
        "external": external,
        "files": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files},
    }


def tokens(value):
    return len(TOKENIZER.encode(value, disallowed_special=()))


def run_library(library, roster):
    corpus = library / "corpus"
    cases = {q["id"]: q for q in load(library / "evaluation/gold.json")}
    servers = [ShortTailServer(corpus, c, 4) for c in ["adaptive", "short_tail"]]
    assert servers[0].tools == servers[1].tools
    rows = []
    try:
        for q in roster:
            case = cases[q]
            ms = [[], []]
            packets = {}
            for i in range(8):
                for k in [0, 1] if i % 2 == 0 else [1, 0]:
                    server = servers[k]
                    # Reuse the loaded immutable index and reset the native session history and call cap.
                    server.history.clear()
                    server.remaining = 4
                    started = time.perf_counter_ns()
                    packet = server.call("search_passages", {"query": case["question"]})
                    elapsed = (time.perf_counter_ns() - started) / 1e6
                    if i:
                        ms[k].append(elapsed)
                    if k in packets:
                        assert packets[k] == packet
                    packets[k] = packet
            a, b = (packets[k] for k in [0, 1])
            n = len(a["sources"])
            assert a == {**b, "sources": b["sources"][:n]}
            extra = b["sources"][n:]
            assert len(extra) <= 1
            check_source_values(b["sources"], corpus)
            available = lines(a["sources"])
            additional = lines(extra)
            facts = {
                c["id"]: {(e["file"], n) for e in c["evidence"] for n in range(e["start"], e["end"] + 1)}
                for c in case["claims"]
                if c.get("evidence") and not c.get("abstention")
            }
            listed = set().union(*facts.values())
            rows.append(
                {
                    "id": q,
                    "changed": bool(extra),
                    "initialFullyAvailableFacts": sorted(k for k, v in facts.items() if v <= available),
                    "newlyCompleteFacts": sorted(
                        k for k, v in facts.items() if v <= (available | additional) and not v <= available
                    ),
                    "extraCitations": [s["citation"] for s in extra],
                    "extraSourceBytes": sum(len(s["text"].encode()) for s in extra),
                    "extraSourceTokens": sum(tokens(s["text"]) for s in extra),
                    "extraPacketTokens": tokens(encode(b)) - tokens(encode(a)),
                    "anyAddedLineInListedEvidence": bool(additional & listed),
                    "baseSHA256": digest(encode(a).encode()),
                    "finishedSHA256": digest(encode(b).encode()),
                    "warmMedianMillis": [round(statistics.median(v), 4) for v in ms],
                }
            )
    finally:
        for s in servers:
            s.library.db.close()
    return rows


def totals(rows):
    result = Counter()
    for r in rows:
        result["questions"] += 1
        result["changed"] += r["changed"]
        result["newlyCompleteFacts"] += len(r["newlyCompleteFacts"])
        result["changedQuestionsCompletingFact"] += bool(r["newlyCompleteFacts"])
        result["suffixOutsideListedEvidence"] += r["changed"] and not r["anyAddedLineInListedEvidence"]
        for k in ["extraSourceBytes", "extraSourceTokens", "extraPacketTokens"]:
            result[k] += r[k]
    summary = dict(result)
    if rows:
        summary["medianOfWarmQuestionMediansMillis"] = [
            round(statistics.median(r["warmMedianMillis"][i] for r in rows), 4) for i in [0, 1]
        ]
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "screen"])
    for name in ["libraries", "private", "freeze", "output"]:
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    freeze = binding(a)
    if a.stage == "freeze":
        if a.freeze.exists():
            assert load(a.freeze) == freeze
        else:
            save(a.freeze, freeze)
        print(encode({k: s["selected"] for k, s in freeze["sources"].items()}))
        return
    assert load(a.freeze) == freeze
    groups, eligible, panel = {}, [], []
    for name, info in freeze["sources"].items():
        rows = run_library(a.libraries / name, info["eligible"])
        groups[name] = {"totals": totals(rows), "questions": rows}
        eligible.extend(rows)
        panel.extend(r for r in rows if r["id"] in info["selected"])
    for name, folder in EXTERNAL.items():
        path = a.private / folder
        rows = run_library(path, [q["id"] for q in load(path / "evaluation/questions.json")])
        groups[name] = {"totals": totals(rows), "questions": rows}
    all_counts, panel_counts = totals(eligible), totals(panel)
    advance = all_counts["changed"] >= 6 and panel_counts["changed"] >= 3 and panel_counts["newlyCompleteFacts"] >= 1
    save(
        a.output,
        {"freeze": freeze, "eligible": all_counts, "preselected": panel_counts, "advance": advance, "groups": groups},
    )
    print(encode({"eligible": all_counts, "preselected": panel_counts, "advance": advance}))


if __name__ == "__main__":
    main()
