"""Evaluate real multi-tool sessions in the complete 54-file heterogeneous source library."""

import argparse
import hashlib
import itertools
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes, verify_trace
from run_pilot import REPO, check_source_values
from run_source_context import MODELS, ContextPilot

from fli_demo.library_comparison_mcp import ComparisonServer
from fli_demo.section_discovery import load_sections

sys.path.insert(0, str(REPO / "scripts"))
import native_library_session as client  # noqa: E402

STUDY = REPO / "demo/source_context"
CONFIGS = ("passages", "labels", "library")
SLOTS = {
    "zip-collisions": ("ambiguous_values", "resolved_scope", "agreement", "conditional_list"),
    "native-travel": ("detail_control", "cross_document", "missing_answer"),
    "census": ("vintage", "annual_vs_cumulative", "level_vs_rank"),
    "mixed": ("scope_exception", "version_clock"),
}


def select():
    out = {}
    for cohort, categories in SLOTS.items():
        cases = load(STUDY / "libraries" / cohort / "evaluation/gold.json")
        for category in categories:
            candidates = [q for q in cases if q["category"] == category]
            chosen = min(
                candidates,
                key=lambda q: hashlib.sha256(("full-files-1203|" + cohort + "|" + q["id"]).encode()).digest(),
            )
            out[cohort + "_" + chosen["id"]] = (cohort, chosen)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for key in ("library", "work", "output", "quota-state"):
        ap.add_argument("--" + key, required=True, type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--until", type=datetime.fromisoformat, required=True)
    args = ap.parse_args()
    assert args.until.tzinfo is not None and not args.work.resolve().is_relative_to(REPO)
    specs = select()
    sources = args.library / "corpus"
    manifest = load(args.library / "provenance/library.json")
    expected = {n: d["sha256"] for n, d in manifest["snapshots"].items()}
    assert {p.name: digest(p.read_bytes()) for p in sources.glob("*.md")} == expected
    files = [Path(__file__), STUDY / "mixture-protocol.md", REPO / "scripts/native_library_session.py"]
    files += [
        REPO / "src/fli_demo" / (n + ".py")
        for n in (
            "library_comparison_mcp",
            "file_library_mcp",
            "section_discovery",
            "section_mcp",
            "source_context",
            "source_context_dates",
            "governing_context",
            "publisher_metadata",
            "table_search",
            "table_lookup",
            "worksheet_grid",
            "worksheet_grid_mcp",
            "file_library_import",
        )
    ]
    seal = {
        "manifestSHA256": digest((args.library / "provenance/library.json").read_bytes()),
        "documents": expected,
        "implementation": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files},
        "selection": {k: {"cohort": g, "id": q["id"], "question": q["question"]} for k, (g, q) in specs.items()},
        "models": list(MODELS),
        "modes": list(CONFIGS),
        "prompt": client.TEMPLATE,
        "lastAllowed": args.until.isoformat(),
    }
    freeze = args.work / "freeze.json"
    if args.stage == "freeze" and not freeze.exists():
        save(freeze, seal)
    assert load(freeze) == seal
    if args.stage == "freeze":
        print(list(specs))
        return
    jobs = list(itertools.product(specs, MODELS, CONFIGS))
    random.Random(618329).shuffle(jobs)

    def where(job):
        key, model, config = job
        return args.work / "sessions" / model / config / key

    sections = {s.reference: s for s in load_sections(sources)}
    thread = threading.local()

    def replay(job, t):
        key, _, config = job
        readers = getattr(thread, "servers", {})
        if config not in readers:
            readers[config] = ComparisonServer(sources, config, 4)
        thread.servers = readers
        rpc = readers[config]
        rpc.history.clear()
        rpc.remaining = 4
        supplied, log = [], []
        for call in t["calls"]:
            pkt = evidence(call)
            action = {"tool": call["tool"], "arguments": call["arguments"]}
            try:
                expected = rpc.call(call["tool"], call["arguments"])
            except ValueError as exc:
                assert pkt is None
                action["localRejection"] = str(exc)
                log.append(action)
                continue
            if pkt is None:
                action["nativeError"] = True
                log.append(action)
                continue
            assert pkt == expected
            check_source_values(pkt["sources"], sources)
            supplied.extend(pkt["sources"])
            action.update(sources=[r["citation"] for r in pkt["sources"]], packetSHA256=digest(encode(pkt).encode()))
            log.append(action)
        return supplied, log

    def acquire(job):
        key, model, config = job
        _, q = specs[key]
        folder = where(job)
        if not (folder / "trace.json").exists():
            ContextPilot.guard(SimpleNamespace(until=args.until, quota_state=args.quota_state))
            client.run(
                sources, config, model, q["question"], folder, module="fli_demo.library_comparison_mcp", modes=CONFIGS
            )
        verify_trace(folder, q["question"], config, model, client.TEMPLATE)

    def inspect(job):
        key, model, config = job
        _, q = specs[key]
        folder = where(job)
        t = verify_trace(folder, q["question"], config, model, client.TEMPLATE)
        supplied, calls = replay(job, t)
        if args.stage == "all" and not (folder / "grade.json").exists():
            result = review_union(
                q,
                normalize_citation_dashes(t["answer"]),
                supplied,
                sources,
                folder / "judges",
                args.quota_state,
                args.until,
                sections,
            )
            save(folder / "grade.json", result)
        g = load(folder / "grade.json")
        return {
            "id": key,
            "sourceId": q["id"],
            "cohort": specs[key][0],
            "question": q["question"],
            "model": model,
            "config": config,
            "repeat": 1,
            "answer": t["answer"],
            "pass": bool(g["pass"] and t["attemptStatus"] == "completed" and supplied and not t["citationIssue"]),
            "grade": g["grade"],
            "review": {k: v for k, v in g.items() if k != "grade"},
            "calls": calls,
            "usage": t["usage"],
            "elapsedSeconds": t["elapsedSeconds"],
            "eventsSHA256": t["eventsSHA256"],
            "nativeCitationIssue": t["citationIssue"],
            "openingVerbatim": bool(
                calls and calls[0]["tool"] == "search_passages" and calls[0]["arguments"] == {"query": q["question"]}
            ),
        }

    if args.stage == "all":
        check_login()
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(acquire, jobs))
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(inspect, jobs))
        return
    rows = [inspect(job) for job in jobs]
    summary = {}
    for model, config in itertools.product(MODELS, CONFIGS):
        sub = [t for t in rows if (t["model"], t["config"]) == (model, config)]
        totals = Counter()
        for t in sub:
            totals.update(t["usage"])
        summary.setdefault(model, {})[config] = {
            "n": len(sub),
            "pass": sum(t["pass"] for t in sub),
            "facts": sum(all(c["correct"] for c in t["grade"]["claims"]) for t in sub),
            "toolCalls": dict(Counter(c["tool"] for t in sub for c in t["calls"])),
            "medianSeconds": median(t["elapsedSeconds"] for t in sub),
            "promptMatched": sum(t["openingVerbatim"] for t in sub),
            "usage": dict(totals),
        }
    record = {"freeze": seal, "byModel": summary, "trials": rows, "azureSpendUSD": 0}
    if args.stage == "publish":
        save(args.output, record)
    else:
        assert record == load(args.output)
    print(encode(summary))


if __name__ == "__main__":
    main()
