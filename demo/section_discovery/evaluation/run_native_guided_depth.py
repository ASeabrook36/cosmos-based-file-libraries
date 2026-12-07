"""Compare exact suggested source navigation with the same native tools and original sources."""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from contiguous_review import prepare_union_evidence, review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import canonical, evidence
from run_native_depth import (
    aggregate,
    code_closure,
    depth_choice,
    inspect_calls,
    normalize_citation_dashes,
    verify_trace,
)
from run_pilot import REPO, check_source_values
from run_source_context import MODELS, ContextPilot
from select_native_guided_depth import build

from fli_demo.guided_library_mcp import GuidedLibraryServer
from fli_demo.section_discovery import load_sections

sys.path.insert(0, str(REPO / "scripts"))
import ask_file_library  # noqa: E402
import ask_guided_library  # noqa: E402

MODES = ("adaptive", "guided")
SELECTION = REPO / "demo/source_context/native-guided-depth-selection.json"


def binding(args):
    selection = load(SELECTION)
    assert build(args.libraries) == selection
    assert ask_guided_library.TEMPLATE == ask_file_library.TEMPLATE
    code = code_closure()
    for file in [
        Path(__file__),
        SELECTION,
        REPO / "demo/section_discovery/evaluation/select_native_guided_depth.py",
        REPO / "src/fli_demo/guided_library_mcp.py",
        REPO / "scripts/ask_guided_library.py",
        REPO / "scripts/native_library_session.py",
    ]:
        code[str(file.resolve().relative_to(REPO))] = digest(file.read_bytes())
    return {
        "selection": selection,
        "selectionSHA256": digest(SELECTION.read_bytes()),
        "codeSHA256": code,
        "answerModels": list(MODELS),
        "configs": list(MODES),
        "successfulToolCap": 4,
        "repeats": 1,
        "nativePromptTemplate": ask_guided_library.TEMPLATE,
        "lastAllowedTime": args.until.isoformat(),
    }


def study_cases(args, freeze):
    data = {}
    for cohort, info in freeze["selection"]["cohorts"].items():
        library = args.libraries / cohort
        corpus = library / "corpus"
        sections = {s.reference: s for s in load_sections(corpus)}
        source = {r["id"]: r for r in load(library / "evaluation/gold.json")}
        for r in info["selected"]:
            q = r["id"]
            data[q] = (cohort, corpus, source[q], sections)
    return data


def session_folder(args, job):
    q, model, mode = job
    return args.work / "sessions" / model / mode / q


def acquire(args, data, job):
    q, model, mode = job
    _, corpus, case, _ = data[q]
    folder = session_folder(args, job)
    if not any((folder / n).exists() for n in ["trace.json", "protocol-failure.json"]):
        ContextPilot.guard(args)
        started = time.monotonic()
        try:
            ask_guided_library.run(corpus, mode, model, case["question"], folder)
        except (RuntimeError, ValueError, AssertionError) as exc:
            events = folder / "events.jsonl"
            if not events.is_file():
                raise
            content = [json.loads(s) for s in events.read_text().splitlines() if s.startswith("{")]
            usage = [e["usage"] for e in content if e["type"] == "turn.completed"]
            save(
                folder / "protocol-failure.json",
                {
                    "reason": str(exc),
                    "eventsSHA256": digest(events.read_bytes()),
                    "elapsedSeconds": round(time.monotonic() - started, 3),
                    "usage": usage[-1] if usage else {},
                },
            )
    if (folder / "trace.json").is_file():
        t = verify_trace(folder, case["question"], mode, model, ask_guided_library.TEMPLATE)
        print("acquired", q, model, mode, t["attemptStatus"], t["evidenceCalls"], flush=True)


def uptake(hint, following):
    if not following or not following["successfulEvidence"] or following["tool"] != hint["tool"]:
        return "unfollowed"
    if following["arguments"] == hint["arguments"]:
        return "exact"
    if following["arguments"].get("citation") == hint["arguments"].get("citation"):
        return "same source and tool"
    return "unfollowed"


def audit_suggestions(corpus, mode, actions, observed=None):
    """Replay each action in both configurations on the same history, including every refused call."""
    servers = {m: GuidedLibraryServer(corpus, m, 4) for m in MODES}
    assert servers["guided"].tools == servers["adaptive"].tools
    originals = []
    augmented = []
    try:
        for idx, call in enumerate(actions):
            name, arg = call["tool"], call["arguments"]
            packets, errors = {}, {}
            for m, server in servers.items():
                try:
                    packets[m] = server.call(name, arg)
                except (ValueError, KeyError) as exc:
                    errors[m] = str(exc)
            assert not errors or len(errors) == 2 and len(set(errors.values())) == 1
            row = dict(call)
            if not call["successfulEvidence"]:
                augmented.append(row)
                continue
            plain, guided = (packets[m] for m in MODES)
            assert plain == {key: value for key, value in guided.items() if key != "nextReads"}
            packet = packets[mode]
            assert digest(encode(packet).encode()) == call["responseSHA256"]
            if observed is not None:
                assert evidence(observed[idx]) == packet
            source = canonical(packet)["sources"]
            check_source_values(source, corpus)
            assert [r["citation"] for r in source] == call["originalCitations"]
            originals.extend(source)
            hints = guided.get("nextReads", [])
            assert len(hints) <= 2 and (not hints or name == "search_passages")
            next_action = actions[idx + 1] if idx + 1 < len(actions) else None
            row["sourceEquivalentPacketSHA256"] = digest(encode(plain).encode())
            row["availableUnderGuidance"] = [
                {"hint": h, "immediateNextCallMatch": uptake(h, next_action)} for h in hints
            ]
            row["hintsShown"] = len(hints) if mode == "guided" else 0
            augmented.append(row)
    finally:
        for server in servers.values():
            server.library.db.close()
    return originals, augmented


def verified(args, data, job):
    q, model, mode = job
    _, corpus, case, sections = data[q]
    trace = verify_trace(session_folder(args, job), case["question"], mode, model, ask_guided_library.TEMPLATE)
    server = GuidedLibraryServer(corpus, mode, 4)
    try:
        received, calls = inspect_calls(server, trace, case, corpus, sections)
    finally:
        server.library.db.close()
    original, calls = audit_suggestions(corpus, mode, calls, trace["calls"])
    assert received == original
    return trace, original, calls


def grade(args, data, job):
    folder = session_folder(args, job)
    if (folder / "protocol-failure.json").is_file():
        return
    trace, original, _ = verified(args, data, job)
    if not trace["answer"].strip():
        return
    _, corpus, case, sections = data[job[0]]
    result = review_union(
        case,
        normalize_citation_dashes(trace["answer"]),
        original,
        corpus,
        folder / "reviews",
        args.quota_state,
        args.until,
        sections,
    )
    save(folder / "grade.json", result)
    print("graded", *job, result["pass"], flush=True)


def measure(args, data, job):
    q, model, mode = job
    cohort, corpus, case, sections = data[q]
    folder = session_folder(args, job)
    base = {"id": q, "cohort": cohort, "model": model, "config": mode, "question": case["question"]}
    if (folder / "protocol-failure.json").is_file():
        fail = load(folder / "protocol-failure.json")
        assert fail["eventsSHA256"] == digest((folder / "events.jsonl").read_bytes())
        return {
            **base,
            **fail,
            "attemptStatus": "protocol_failure",
            "calls": [],
            "answer": "",
            "pass": False,
            "allFactsCorrect": False,
            "openingMatches": False,
            "depthChoice": "protocol failure",
        }
    trace, original, calls = verified(args, data, job)
    grade = load(folder / "grade.json") if trace["answer"].strip() else {"pass": False}
    _, spans, invalid = prepare_union_evidence(
        case, normalize_citation_dashes(trace["answer"]), original, corpus, sections
    )
    if "spanning" in grade:
        assert encode(spans) == encode(grade["spanning"]) and encode(invalid) == encode(grade["invalid"])
    success = [c for c in calls if c["successfulEvidence"]]
    assert len(success) <= 4
    first = calls[0] if calls else {}
    return {
        **base,
        **{k: trace[k] for k in ["answer", "usage", "elapsedSeconds", "attemptStatus", "eventsSHA256", "promptSHA256"]},
        "sessionSHA256": digest(trace["session"].encode()) if trace["session"] else None,
        "evidenceCalls": len(success),
        "calls": calls,
        "depthChoice": depth_choice({c["tool"] for c in success}),
        "requestedDepthChoice": depth_choice({c["tool"] for c in calls}),
        "openingMatches": bool(
            first.get("successfulEvidence")
            and first["tool"] == "search_passages"
            and first["arguments"] == {"query": case["question"]}
        ),
        "openingOriginalSHA256": first.get("sourceEquivalentPacketSHA256"),
        "grade": grade,
        "nativeCitationIssue": trace["citationIssue"],
        "pass": bool(
            trace["attemptStatus"] == "completed"
            and success
            and grade["pass"]
            and not invalid
            and not trace["citationIssue"]
        ),
        "allFactsCorrect": bool(grade.get("grade")) and all(c["correct"] for c in grade["grade"]["claims"]),
    }


def summarize(rows):
    report = aggregate(rows)
    report.pop("passesUnderSingleResultReferenceCheck")
    counters = Counter()
    for r in rows:
        hints = [h for c in r["calls"] for h in c.get("availableUnderGuidance", [])]
        counters["sessionsWithPossibleHint"] += bool(hints)
        counters["sessionsWithExactMatch"] += any(h["immediateNextCallMatch"] == "exact" for h in hints)
        counters["allFactsCorrect"] += r["allFactsCorrect"]
        counters["stoppedAfterOpening"] += r["openingMatches"] and r.get("evidenceCalls") == 1
        counters["possibleHints"] += len(hints)
        counters["hintsActuallyShown"] += sum(c.get("hintsShown", 0) for c in r["calls"])
        counters.update(
            {
                k: sum(h["immediateNextCallMatch"] == k for h in hints)
                for k in ["exact", "same source and tool", "unfollowed"]
            }
        )
    report["hintCounts"] = dict(counters)
    report["successfulDepthChoices"] = dict(Counter(r["depthChoice"] for r in rows))
    return report


def publish(args, frozen, data, jobs):
    rows = [measure(args, data, job) for job in jobs]
    sessions = [r["sessionSHA256"] for r in rows if r.get("sessionSHA256")]
    assert len(sessions) == len(set(sessions))
    by = {}
    for model in MODELS:
        arms = {mode: {r["id"]: r for r in rows if (r["model"], r["config"]) == (model, mode)} for mode in MODES}
        pairs = []
        for q, guided in sorted(arms["guided"].items()):
            ordinary = arms["adaptive"][q]
            if guided.get("promptSHA256") and ordinary.get("promptSHA256"):
                assert guided["promptSHA256"] == ordinary["promptSHA256"]
            matched = guided["openingMatches"] and ordinary["openingMatches"]
            if matched:
                assert guided["openingOriginalSHA256"] == ordinary["openingOriginalSHA256"]
            pairs.append(
                {
                    "id": q,
                    "sourceIdenticalVerbatimOpening": matched,
                    "adaptivePass": ordinary["pass"],
                    "guidedPass": guided["pass"],
                }
            )
        by[model] = {"byConfig": {mode: summarize(list(v.values())) for mode, v in arms.items()}, "pairs": pairs}
    save(
        args.output,
        {
            "freeze": frozen,
            "byModel": by,
            "trials": rows,
            "provider": "ChatGPT-authenticated Codex",
            "azureSpendUSD": 0,
        },
    )
    print(encode({m: {a: v["passes"] for a, v in z["byConfig"].items()} for m, z in by.items()}))


def replay(args, frozen, data):
    record = load(args.output)
    assert record["freeze"] == frozen
    counts = Counter()
    for row in record["trials"]:
        _, corpus, case, sections = data[row["id"]]
        original, calls = audit_suggestions(corpus, row["config"], row["calls"])
        assert calls == row["calls"]
        _, spans, invalid = prepare_union_evidence(
            case, normalize_citation_dashes(row["answer"]), original, corpus, sections
        )
        if row.get("grade", {}).get("grade"):
            assert encode(spans) == encode(row["grade"]["spanning"]) and encode(invalid) == encode(
                row["grade"]["invalid"]
            )
        assert not row["pass"] or not invalid
        counts["sessions"] += 1
        counts["calls"] += sum(c["successfulEvidence"] for c in calls)
        counts["originalRanges"] += len(original)
    print(encode(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "all", "answer", "grade", "publish", "replay"])
    p.add_argument("--libraries", type=Path, default=REPO / "demo/source_context/libraries")
    for f in ["work", "quota-state", "output"]:
        p.add_argument("--" + f, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.until.tzinfo is None or args.work.resolve().is_relative_to(REPO) or not 1 <= args.workers <= 12:
        p.error("Use a private work folder, explicit deadline and one to twelve workers")
    frozen = binding(args)
    data = study_cases(args, frozen)
    if args.stage == "replay":
        replay(args, frozen, data)
        return
    target = args.work / "freeze.json"
    if target.exists():
        assert load(target) == frozen
    elif args.stage == "freeze":
        save(target, frozen)
    else:
        p.error("Freeze the inputs before starting")
    jobs = list(itertools.product(sorted(data), MODELS, MODES))
    random.Random(974512).shuffle(jobs)
    if args.stage in {"all", "answer", "grade"}:
        check_login()
        stages = [acquire, grade] if args.stage == "all" else [acquire] if args.stage == "answer" else [grade]
        for fn in stages:
            with ThreadPoolExecutor(args.workers) as pool:
                list(pool.map(lambda j, procedure=fn: procedure(args, data, j), jobs))
    if args.stage == "publish":
        publish(args, frozen, data, jobs)


if __name__ == "__main__":
    main()
