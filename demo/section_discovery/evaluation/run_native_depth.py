"""Measure optional section and governing-context tools in real, single-session Codex clients."""

from __future__ import annotations

import argparse
import ast
import itertools
import json
import random
import re
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from contiguous_review import prepare_union_evidence, review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import canonical, evidence
from run_pilot import HERE, REPO, check_source_values, citations
from run_source_context import MODELS, ContextPilot
from score_pilot import TOKENIZER
from select_native_depth import build

from fli_demo.section_discovery import load_sections

CONFIGS = ("search", "adaptive")
SELECTION = REPO / "demo/source_context/native-depth-selection.json"


def contract():
    if str(REPO / "scripts") not in sys.path:
        sys.path.insert(0, str(REPO / "scripts"))
    import ask_file_library

    from fli_demo.file_library_mcp import FileLibraryServer

    return ask_file_library, FileLibraryServer


def code_closure():
    """Hash the transitive first-party module files imported by the panel, client and server."""
    roots = [REPO / "src", REPO / "scripts", HERE]
    todo = [Path(__file__).resolve(), REPO / "src/fli_demo/file_library_mcp.py", REPO / "scripts/ask_file_library.py"]
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        # The integrated server's optional table and time modules are loaded only by a separate mode.
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
                dirs = roots
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else [a.name for a in node.names]
                dirs = [path.parents[node.level - 1]] if node.level else roots
            else:
                continue
            for name in names:
                for rd in dirs:
                    stem = rd.joinpath(*name.split("."))
                    match = next((v for v in [stem.with_suffix(".py"), stem / "__init__.py"] if v.is_file()), None)
                    if match:
                        todo.append(match.resolve())
                        break
    return {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in sorted(seen)}


def binding(args):
    selected = load(SELECTION)
    assert build(args.libraries) == selected
    client, _ = contract()
    code = code_closure()
    for name in ("source_context", "governing_context", "publisher_metadata"):
        assert "src/fli_demo/" + name + ".py" in code
    return {
        "selection": selected,
        "selectionSHA256": digest(SELECTION.read_bytes()),
        "codeSHA256": code,
        "models": list(MODELS),
        "configs": list(CONFIGS),
        "successfulToolCap": 4,
        "repeats": 1,
        "nativePromptTemplate": client.TEMPLATE,
        "lastAllowedTime": args.until.isoformat(),
    }


def verify_trace(folder, question, config, model, template):
    t = load(folder / "trace.json")
    assert (t["question"], t["config"], t["model"]) == (question, config, model)
    assert t["promptSHA256"] == digest((template + question).encode()) == digest((folder / "prompt.txt").read_bytes())
    assert t["eventsSHA256"] == digest((folder / "events.jsonl").read_bytes())
    rows = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines() if line.startswith("{")]
    sessions = [r["thread_id"] for r in rows if r["type"] == "thread.started"]
    usage = [r["usage"] for r in rows if r["type"] == "turn.completed"]
    assert sessions == ([t["session"]] if t["session"] else []) and usage == ([t["usage"]] if t["usage"] else [])
    items = [r["item"] for r in rows if r["type"] == "item.completed"]
    assert [it["type"] for it in items] == t["observedItemTypes"]
    assert all(it["type"] in {"reasoning", "plan", "error", "agent_message", "mcp_tool_call"} for it in items)
    messages = [it["text"] for it in items if it["type"] == "agent_message"]
    assert t["answer"] == (messages[-1] if messages else "")
    actions = [it for it in items if it["type"] == "mcp_tool_call"]
    assert len(actions) == len(t["calls"])
    for event, action in zip(actions, t["calls"], strict=True):
        assert event["server"] in {"section_library", "file_library"}
        assert all(event.get(k) == v for k, v in action.items())
    return t


def normalize_citation_dashes(answer):
    return re.sub(r"([\w.-]+\.md:L\d+)–L?(\d+)", r"\1-L\2", answer)


def lines(rows):
    return {(r["document"], n) for r in rows for n in range(r["start_line"], r["end_line"] + 1)}


def inspect_calls(server, t, case, corpus, sections):
    acquired = set()
    by_citation = {}
    originals = []
    report = []
    annotated = {
        c["id"]: {(e["file"], n) for e in c["evidence"] for n in range(e["start"], e["end"] + 1)}
        for c in case["claims"]
        if c.get("evidence") and not c.get("abstention")
    }
    used = citations(normalize_citation_dashes(t["answer"]))
    for call in t["calls"]:
        tool, arg = call["tool"], call["arguments"]
        packet = evidence(call)
        action = {
            "tool": tool,
            "arguments": arg,
            "nativeStatus": call["status"],
            "successfulEvidence": packet is not None,
        }
        try:
            expected = server.call(tool, arg)
        except (ValueError, KeyError) as exc:
            assert packet is None
            action["localError"] = str(exc)
            report.append(action)
            continue
        if packet is None:
            action["nativeError"] = call["error"] or (call["result"] or {}).get("content")
            report.append(action)
            continue
        assert expected == packet
        rows = canonical(packet)["sources"]
        check_source_values(rows, corpus)
        visible = lines(rows)
        new = visible - acquired
        before = {k for k, v in annotated.items() if v <= acquired}
        action.update(
            responseSHA256=digest(encode(packet).encode()),
            originalCitations=[r["citation"] for r in rows],
            visiblePacketTokens=len(TOKENIZER.encode(encode(packet), disallowed_special=())),
            originalSourceTokens=sum(len(TOKENIZER.encode(r["text"], disallowed_special=())) for r in rows),
            newSourceLines=len(new),
            newSourceLinesAlsoCited=sum(
                any(doc == f and first <= n <= last for f, first, last in used) for doc, n in new
            ),
        )
        if tool == "open_section":
            anchor = by_citation.get(arg.get("citation"))
            if anchor:
                section = sections[anchor["reference"]]
                extent = {(section.document.name, n) for n in range(section.start, section.end + 1)}
                action["anchoredSection"] = {
                    "reference": section.reference,
                    "start": section.start,
                    "end": section.end,
                    "linesFromAuthoredSection": len(visible & extent),
                    "deliveredWholeAuthoredSection": extent <= visible,
                }
        acquired.update(visible)
        action["newlyCompleteListedFacts"] = sorted(
            k for k, v in annotated.items() if v <= acquired and k not in before
        )
        report.append(action)
        originals.extend(rows)
        by_citation.update({r["citation"]: r for r in rows})
    return originals, report


def inputs(args):
    selected = load(SELECTION)["cohorts"]
    data = {}
    for cohort, record in selected.items():
        study = args.libraries / cohort
        cases = {q["id"]: q for q in load(study / "evaluation/gold.json")}
        sections = {s.reference: s for s in load_sections(study / "corpus")}
        for chosen in record["selected"]:
            q = chosen["id"]
            data[q] = (cohort, study / "corpus", cases[q], sections)
    return data


def jobs(data):
    result = list(itertools.product(sorted(data), MODELS, CONFIGS))
    random.Random(62438).shuffle(result)
    return result


def directory(args, job):
    q, model, config = job
    return args.work / "sessions" / model / config / q


def acquire(args, data, job):
    client, Server = contract()
    q, model, config = job
    _, corpus, case, sections = data[q]
    folder = directory(args, job)
    if (folder / "protocol-failure.json").exists():
        return
    if not (folder / "trace.json").exists():
        ContextPilot.guard(SimpleNamespace(until=args.until, quota_state=args.quota_state))
        started = time.monotonic()
        try:
            client.run(corpus, config, model, case["question"], folder)
        except (ValueError, AssertionError, RuntimeError) as exc:
            events = folder / "events.jsonl"
            if not events.is_file():
                raise
            log = [json.loads(line) for line in events.read_text().splitlines() if line.startswith("{")]
            usage = [e["usage"] for e in log if e["type"] == "turn.completed"]
            save(
                folder / "protocol-failure.json",
                {
                    "reason": str(exc),
                    "eventsSHA256": digest(events.read_bytes()),
                    "elapsedSeconds": round(time.monotonic() - started, 3),
                    "usage": usage[-1] if usage else {},
                },
            )
            return
    t = verify_trace(folder, case["question"], config, model, client.TEMPLATE)
    inspect_calls(Server(corpus, config, 4), t, case, corpus, sections)
    print("acquired", q, model, config, t["attemptStatus"], t["evidenceCalls"], flush=True)


def grade(args, data, job):
    client, Server = contract()
    q, model, config = job
    _, corpus, case, sections = data[q]
    folder = directory(args, job)
    if (folder / "protocol-failure.json").exists():
        return
    t = verify_trace(folder, case["question"], config, model, client.TEMPLATE)
    if not t["answer"].strip():
        return
    orig, _ = inspect_calls(Server(corpus, config, 4), t, case, corpus, sections)
    out = review_union(
        case,
        normalize_citation_dashes(t["answer"]),
        orig,
        corpus,
        folder / "reviews",
        args.quota_state,
        args.until,
        sections,
    )
    save(folder / "grade.json", out)
    print("graded", q, model, config, out["pass"], flush=True)


def depth_choice(names):
    section = "open_section" in names
    govern = "inspect_context" in names
    return "both" if section and govern else "section" if section else "governing" if govern else "search alone"


def measure(args, data, job):
    client, Server = contract()
    q, model, config = job
    cohort, corpus, case, sections = data[q]
    folder = directory(args, job)
    base = {
        "id": q,
        "cohort": cohort,
        "model": model,
        "config": config,
        "category": case["category"],
        "question": case["question"],
    }
    if (folder / "protocol-failure.json").exists():
        fail = load(folder / "protocol-failure.json")
        assert fail["eventsSHA256"] == digest((folder / "events.jsonl").read_bytes())
        return {
            **base,
            "pass": False,
            "attemptStatus": "protocol_failure",
            "error": fail,
            "calls": [],
            "usage": fail["usage"],
            "answer": "",
            "elapsedSeconds": fail["elapsedSeconds"],
            "depthChoice": "protocol failure",
            "openingMatches": False,
        }
    t = verify_trace(folder, case["question"], config, model, client.TEMPLATE)
    orig, calls = inspect_calls(Server(corpus, config, 4), t, case, corpus, sections)
    success = [c for c in calls if c["successfulEvidence"]]
    assert len(success) <= 4
    grade = load(folder / "grade.json") if t["answer"].strip() else {"pass": False}
    _, spanning, invalid = prepare_union_evidence(case, normalize_citation_dashes(t["answer"]), orig, corpus, sections)
    if "spanning" in grade:
        assert encode(spanning) == encode(grade["spanning"]) and encode(invalid) == encode(grade["invalid"])
    depth = depth_choice({c["tool"] for c in success})
    attempted_depth = depth_choice({c["tool"] for c in calls})
    first = calls[0] if calls else {}
    opening = bool(
        first.get("successfulEvidence")
        and first.get("tool") == "search_passages"
        and first.get("arguments") == {"query": case["question"]}
    )
    ok = bool(
        t["attemptStatus"] == "completed" and success and not invalid and not t["citationIssue"] and grade["pass"]
    )
    return {
        **base,
        "answer": t["answer"],
        "attemptStatus": t["attemptStatus"],
        "pass": ok,
        "singleResultReferencePass": ok and not spanning,
        "grade": grade,
        "nativeCitationIssue": t["citationIssue"],
        "calls": calls,
        "evidenceCalls": len(success),
        "openingMatches": opening,
        "openingPacketSHA256": first.get("responseSHA256"),
        "depthChoice": depth,
        "requestedDepthChoice": attempted_depth,
        "sessionSHA256": digest(t["session"].encode()) if t["session"] else None,
        "promptSHA256": t["promptSHA256"],
        "eventsSHA256": t["eventsSHA256"],
        "usage": t["usage"],
        "elapsedSeconds": t["elapsedSeconds"],
    }


def aggregate(rows):
    seconds = [r["elapsedSeconds"] for r in rows if r["elapsedSeconds"] is not None]
    usage = Counter()
    tool_names = Counter()
    extras = Counter()
    for r in rows:
        usage.update(r["usage"])
        for call in r["calls"]:
            if call["successfulEvidence"]:
                tool_names[call["tool"]] += 1
                for k in ["originalSourceTokens", "visiblePacketTokens", "newSourceLines", "newSourceLinesAlsoCited"]:
                    extras[k] += call[k]
    return {
        "sessions": len(rows),
        "passes": sum(r["pass"] for r in rows),
        "passesUnderSingleResultReferenceCheck": sum(r.get("singleResultReferencePass", False) for r in rows),
        "matchedVerbatimOpening": sum(r["openingMatches"] for r in rows),
        "completed": sum(r["attemptStatus"] == "completed" for r in rows),
        "emittedToolCalls": sum(len(r["calls"]) for r in rows),
        "successfulCallsByTool": dict(tool_names),
        "medianSeconds": round(statistics.median(seconds), 2) if seconds else None,
        "usage": dict(usage),
        "evidenceTotals": dict(extras),
    }


def publish(args, seal, data, plan):
    rows = [measure(args, data, job) for job in plan]
    keys = [r["sessionSHA256"] for r in rows if r.get("sessionSHA256")]
    assert len(keys) == len(set(keys))
    by = {}
    for m in MODELS:
        sets = {a: [r for r in rows if r["model"] == m and r["config"] == a] for a in CONFIGS}
        by_q = {r["id"]: r for r in sets["search"]}
        pairs = []
        for ad in sets["adaptive"]:
            base = by_q[ad["id"]]
            matches = base["openingMatches"] and ad["openingMatches"]
            if matches:
                assert base["openingPacketSHA256"] == ad["openingPacketSHA256"]
            if base.get("promptSHA256") and ad.get("promptSHA256"):
                assert base["promptSHA256"] == ad["promptSHA256"]
            pairs.append(
                {
                    "id": ad["id"],
                    "searchPass": base["pass"],
                    "adaptivePass": ad["pass"],
                    "depthChoice": ad["depthChoice"],
                    "sameVerbatimOpeningPacket": matches,
                    "searchEvidenceCalls": base.get("evidenceCalls", 0),
                    "adaptiveEvidenceCalls": ad.get("evidenceCalls", 0),
                }
            )
        by[m] = {
            "byConfig": {k: aggregate(v) for k, v in sets.items()},
            "byAdaptiveChoice": {
                choice: aggregate([r for r in sets["adaptive"] if r["depthChoice"] == choice])
                for choice in sorted({r["depthChoice"] for r in sets["adaptive"]})
            },
            "pairs": pairs,
        }
    save(
        args.output,
        {"freeze": seal, "byModel": by, "trials": rows, "provider": "ChatGPT-authenticated Codex", "azureSpendUSD": 0},
    )
    print(encode({m: {a: z["passes"] for a, z in v["byConfig"].items()} for m, v in by.items()}))


def public_replay(args, seal, data):
    report = load(args.output)
    assert seal == report["freeze"]
    _, Server = contract()
    count = Counter()
    for row in report["trials"]:
        cohort, corpus, case, sections = data[row["id"]]
        assert row["cohort"] == cohort and row["question"] == case["question"]
        server = Server(corpus, row["config"], 4)
        originals = []
        for call in row["calls"]:
            if not call["successfulEvidence"]:
                continue
            packet = server.call(call["tool"], call["arguments"])
            assert digest(encode(packet).encode()) == call["responseSHA256"]
            source = canonical(packet)["sources"]
            assert [r["citation"] for r in source] == call["originalCitations"]
            originals.extend(source)
            count["successfulCalls"] += 1
        _, spanning, invalid = prepare_union_evidence(
            case, normalize_citation_dashes(row["answer"]), originals, corpus, sections
        )
        if row.get("grade", {}).get("grade"):
            assert encode(row["grade"]["invalid"]) == encode(invalid)
            assert encode(row["grade"]["spanning"]) == encode(spanning)
        assert not row["pass"] or not invalid
        count["sessions"] += 1
        count["sourceRanges"] += len(originals)
    print(encode(count))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "answer", "grade", "all", "publish", "replay"])
    p.add_argument("--libraries", type=Path, default=REPO / "demo/source_context/libraries")
    for name in ["work", "output", "quota-state"]:
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.until.tzinfo is None or args.work.resolve().is_relative_to(REPO) or not 1 <= args.workers <= 12:
        p.error("Use a private working directory, explicit deadline, and 1-12 workers")
    seal = binding(args)
    if args.stage == "replay":
        public_replay(args, seal, inputs(args))
        return
    path = args.work / "freeze.json"
    if path.exists():
        assert load(path) == seal
    elif args.stage == "freeze":
        save(path, seal)
    else:
        p.error("Freeze before answering")
    data = inputs(args)
    plan = jobs(data)
    if args.stage in ["answer", "all", "grade"]:
        check_login()
        steps = [acquire, grade] if args.stage == "all" else [acquire] if args.stage == "answer" else [grade]
        for step in steps:
            with ThreadPoolExecutor(args.workers) as pool:
                list(pool.map(lambda job, fn=step: fn(args, data, job), plan))
    if args.stage == "publish":
        publish(args, seal, data, plan)


if __name__ == "__main__":
    main()
