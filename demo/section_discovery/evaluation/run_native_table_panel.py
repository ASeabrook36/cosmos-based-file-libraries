"""Run paired actual Codex MCP sessions, preserve first attempts and replay the native evidence offline."""

import argparse
import itertools
import json
import random
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_pilot import HERE, REPO, check_source_values, opaque, slug
from run_source_context import JUDGE, MODELS, ContextPilot, configure_model
from score_pilot import TOKENIZER, verification_receipts

sys.path.insert(0, str(REPO / "scripts"))
from ask_table_library import CONFIGS, TEMPLATE, BudgetServer, run  # noqa: E402


def seal(study, until):
    manifest = load(study / "evaluation/manifest.json")
    assert {p.name: digest(p.read_bytes()) for p in (study / "corpus").glob("*.md")} == manifest["documents"]
    for name in ("questions", "gold"):
        assert digest((study / "evaluation" / (name + ".json")).read_bytes()) == manifest[name + "SHA256"]
    files = [
        Path(__file__),
        REPO / "scripts/ask_table_library.py",
        REPO / "scripts/ask_section_library.py",
        REPO / "demo/source_context/exact-lookup-protocol.md",
        REPO / "demo/source_context/native-collision-protocol.md",
    ]
    files += [
        HERE / (f + ".py")
        for f in ("run_native_context", "run_source_context", "run_hard", "run_pilot", "quota_cli", "score_pilot")
    ]
    files += [
        REPO / "src/fli_demo" / (f + ".py")
        for f in (
            "table_lookup",
            "table_lookup_mcp",
            "table_search",
            "table_search_mcp",
            "source_context",
            "source_context_mcp",
            "source_context_dates",
            "section_discovery",
            "section_mcp",
        )
    ]
    return {
        "manifest": manifest,
        "models": MODELS,
        "configurations": CONFIGS,
        "repeats": 1,
        "successfulToolAllowance": 4,
        "promptTemplate": TEMPLATE,
        "until": until.isoformat(),
        "files": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files},
    }


def verify_native(folder, question, config, model):
    t = load(folder / "trace.json")
    assert (t["question"], t["config"], t["model"]) == (question, config, model)
    assert t["promptSHA256"] == digest((TEMPLATE + question).encode()) == digest((folder / "prompt.txt").read_bytes())
    assert t["eventsSHA256"] == digest((folder / "events.jsonl").read_bytes())
    events = [json.loads(s) for s in (folder / "events.jsonl").read_text().splitlines() if s.startswith("{")]
    sessions = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    assert sessions == ([t["session"]] if t["session"] else [])
    usage = [e["usage"] for e in events if e["type"] == "turn.completed"]
    assert usage == ([t["usage"]] if t["usage"] else [])
    items = [e["item"] for e in events if e["type"] == "item.completed"]
    assert [it["type"] for it in items] == t["observedItemTypes"]
    messages = [it["text"] for it in items if it["type"] == "agent_message"]
    assert (messages[-1] if messages else "") == t["answer"]
    tools = [it for it in items if it["type"] == "mcp_tool_call"]
    assert len(tools) == len(t["calls"])
    for it, c in zip(tools, t["calls"], strict=True):
        assert it["server"] == "section_library" and all(it.get(k) == v for k, v in c.items())
    return t


def acquire(pilot, job, model):
    q, config, _ = job
    question = pilot.questions_by_id[q]
    folder = pilot.work / "native" / slug(job)
    if not (folder / "trace.json").is_file():
        pilot.guard()
        run(pilot.corpus, config, model, question, folder)
    t = verify_native(folder, question, config, model)
    observations = []
    for c in t["calls"]:
        packet = evidence(c)
        if packet is not None:
            check_source_values(packet["sources"], pilot.corpus)
            observations.append({"name": c["tool"], "arguments": c["arguments"], "result": packet})
    assert len(observations) <= 4
    item = {
        "id": q,
        "arm": config,
        "repeat": 1,
        "question": question,
        "answer": t["answer"],
        "observations": observations,
    }
    save(pilot.work / "answers" / (slug(job) + ".json"), item)
    print("completed", q, config, model, t["attemptStatus"], len(observations), flush=True)


def replay_call(server, c, corpus):
    actual = evidence(c)
    if actual is None:
        rejection = None
        try:
            server.call(c["tool"], c["arguments"])
        except (ValueError, KeyError) as exc:
            rejection = str(exc)
        error = c["error"] or (c["result"] or {}).get("content")
        return {
            "tool": c["tool"],
            "arguments": c["arguments"],
            "status": c["status"],
            "error": error,
            "localRejection": rejection,
        }
    expected = server.call(c["tool"], c["arguments"])
    assert actual == expected
    check_source_values(actual["sources"], corpus)
    match = actual.get("match", {})
    return {
        "tool": c["tool"],
        "arguments": c["arguments"],
        "status": c["status"],
        "packetSHA256": digest(encode(actual).encode()),
        "visiblePacketTokens": len(TOKENIZER.encode(encode(actual), disallowed_special=())),
        "sourceCitations": [v["citation"] for v in actual["sources"]],
        "matchCount": match.get("matchedRows"),
        "complete": match.get("complete"),
        "labeledRows": len(actual.get("boundCells", [])),
    }


def publish(args, jobs, frozen):
    receipts, rows, seen = {}, [], set()
    for model in MODELS:
        work = args.work / model
        configure_model(JUDGE)
        receipts[model] = verification_receipts(work / "reviews")
        for job in jobs:
            q, config, rep = job
            folder = work / "native" / slug(job)
            question = load(work / "answers" / (slug(job) + ".json"))["question"]
            t = verify_native(folder, question, config, model)
            if t["session"]:
                assert t["session"] not in seen
                seen.add(t["session"])
            verifier = BudgetServer(args.corpus, config)
            calls = [replay_call(verifier, c, args.corpus) for c in t["calls"]]
            g = load(work / "reviews" / opaque(job) / "final.json")
            usable = t["attemptStatus"] == "completed" and t["evidenceCalls"] > 0 and not t["citationIssue"]
            rows.append(
                {
                    "id": q,
                    "config": config,
                    "repeat": rep,
                    "model": model,
                    "question": question,
                    "answer": t["answer"],
                    "pass": bool(usable and g["pass"]),
                    "grade": g["grade"],
                    "adjudicated": g["adjudicated"],
                    "attemptStatus": t["attemptStatus"],
                    "citationIssue": t["citationIssue"],
                    "providerErrors": t["errors"],
                    "elapsedSeconds": t["elapsedSeconds"],
                    "usage": t["usage"],
                    "eventsSHA256": t["eventsSHA256"],
                    "promptSHA256": t["promptSHA256"],
                    "sessionHash": digest(t["session"].encode()) if t["session"] else None,
                    "tools": calls,
                }
            )
    summary = {}
    for model in MODELS:
        summary[model] = {}
        for config in CONFIGS:
            group = [r for r in rows if (r["model"], r["config"]) == (model, config)]
            usage = Counter()
            tools = Counter()
            for r in group:
                usage.update(r["usage"])
                tools.update(c["tool"] for c in r["tools"])
            summary[model][config] = {
                "trials": len(group),
                "strictPasses": sum(r["pass"] for r in group),
                "semanticAllClaimsCorrect": sum(
                    bool(g := r["grade"]["claims"]) and all(c["correct"] for c in g) and not r["grade"]["materialExtra"]
                    for r in group
                ),
                "medianSessionSeconds": median(r["elapsedSeconds"] for r in group),
                "toolCounts": dict(tools),
                "visiblePacketTokens": sum(c.get("visiblePacketTokens", 0) for r in group for c in r["tools"]),
                "usage": dict(usage),
                "failedSessions": sum(r["attemptStatus"] != "completed" for r in group),
                "sessionsWithTypedLookup": sum(any(c["tool"] == "lookup_rows" for c in r["tools"]) for r in group),
            }
    save(
        args.output,
        {
            "study": "Native exact ZIP-collision MCP decision panel",
            "freeze": frozen,
            "byModel": summary,
            "trials": rows,
            "nativeSessionCount": len(seen),
            "verifiedBlindJudgeReceipts": receipts,
            "azureSpendUSD": 0,
        },
    )
    print(encode(summary))


def replay_published(args):
    report = load(args.output)
    checked = 0
    for row in report["trials"]:
        server = BudgetServer(args.corpus, row["config"])
        for c in row["tools"]:
            if "packetSHA256" in c:
                packet = server.call(c["tool"], c["arguments"])
                assert digest(encode(packet).encode()) == c["packetSHA256"]
                check_source_values(packet["sources"], args.corpus)
                checked += 1
            elif c.get("localRejection") is not None:
                try:
                    server.call(c["tool"], c["arguments"])
                except (ValueError, KeyError) as exc:
                    assert str(exc) == c["localRejection"]
                else:
                    raise ValueError("Previously rejected call unexpectedly succeeded")
        assert digest((TEMPLATE + row["question"]).encode()) == row["promptSHA256"]
    print(f"Verified {len(report['trials'])} prompts and {checked} original MCP packets.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for flag in ("study", "work", "output", "quota-state"):
        ap.add_argument("--" + flag, type=Path, required=True)
    ap.add_argument("--until", type=datetime.fromisoformat, required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--model", choices=MODELS, default=MODELS[0])
    args = ap.parse_args()
    assert args.until.tzinfo and not args.work.resolve().is_relative_to(REPO) and 1 <= args.workers <= 8
    args.study = args.study.resolve()
    args.work = args.work.resolve()
    args.corpus = args.study / "corpus"
    args.questions = args.study / "evaluation/questions.json"
    args.gold = args.study / "evaluation/gold.json"
    args.descriptions = args.work / "unused.json"
    args.seal = "freeze.json"
    args.followup_budget = 3
    args.module = None
    if args.stage == "replay":
        replay_published(args)
        return
    frozen = seal(args.study, args.until)
    frozen = json.loads(json.dumps(frozen))
    path = args.work / "freeze.json"
    if args.stage == "freeze" and not path.exists():
        save(path, frozen)
    assert load(path) == frozen
    jobs = list(itertools.product(sorted(v["id"] for v in load(args.questions)), CONFIGS, [1]))
    random.Random(78431).shuffle(jobs)
    if args.stage == "publish":
        publish(args, jobs, frozen)
    elif args.stage == "all":
        check_login()
        args.work = args.work / args.model
        pilot = ContextPilot(args, "context")
        pilot.guard(True)
        pilot.parallel_map(lambda j: acquire(pilot, j, args.model), jobs)
        configure_model(JUDGE)
        pilot.gold = {q["id"]: q for q in load(args.gold)}
        pilot.parallel_map(pilot.grade, jobs)
        pilot.guard(True)


if __name__ == "__main__":
    main()
