"""Measure the native single-session Codex/MCP demo and replay its actual tool calls offline."""

import argparse
import itertools
import json
import random
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from quota_cli import check_login, clean_env, digest, encode, load, save
from run_pilot import HERE, REPO, check_source_values, opaque, slug
from run_source_context import JUDGE, MODELS, ContextPilot, configure_model
from score_pilot import TOKENIZER, verification_receipts

from fli_demo.local_retrieval_mcp import RetrievalServer
from fli_demo.source_view import expand

NATIVE = REPO / "scripts/ask_section_library.py"
CONFIGS = {
    "plain": ("plain", "raw"),
    "context": ("context", "raw"),
    "compact": ("context", "compact"),
    "rows": ("row_first", "compact"),
}


def evidence(call):
    raw = call["result"]
    if call["status"] != "completed" or not raw or raw.get("isError") or raw.get("is_error"):
        return None
    packet = raw.get("structured_content") or raw.get("structuredContent")
    other = json.loads(raw["content"][0]["text"])
    if packet is not None and packet != other:
        raise ValueError("The native client's two evidence representations disagree")
    return other


def canonical(packet):
    return expand(packet) if "documents" in packet else packet


def seal_inputs(args):
    manifest = load(args.study / "evaluation/manifest.json")
    assert {p.name: digest(p.read_bytes()) for p in args.corpus.glob("*.md")} == manifest["documents"]
    assert digest(args.questions.read_bytes()) == manifest["questionsSHA256"]
    assert digest(args.gold.read_bytes()) == manifest["goldSHA256"]
    files = [Path(__file__), NATIVE, args.protocol]
    files += [HERE / (p + ".py") for p in ("run_source_context", "run_hard", "run_pilot", "quota_cli", "score_pilot")]
    files += [
        REPO / "src/fli_demo" / (p + ".py")
        for p in (
            "local_retrieval_mcp",
            "source_context",
            "source_context_dates",
            "source_context_mcp",
            "source_view",
            "section_discovery",
            "table_search",
            "table_search_mcp",
            "section_mcp",
            "section_links_mcp",
        )
    ]
    return {
        "manifest": manifest,
        "configurations": {k: list(CONFIGS[k]) for k in args.configs},
        "models": args.models,
        "repeats": args.repeats,
        "searchAllowance": 4,
        "until": args.until.isoformat(),
        "implementation": {str(p.resolve().relative_to(REPO)): digest(p.read_bytes()) for p in files},
    }


def answer(pilot, job, model):
    q, config, rep = job
    question = pilot.questions_by_id[q]
    arm, presentation = CONFIGS[config]
    folder = pilot.work / "native" / slug(job)
    folder.mkdir(parents=True, exist_ok=True)
    trace_path, events = folder / "trace.json", folder / "events.jsonl"
    opts = [
        sys.executable,
        str(NATIVE),
        "--corpus",
        str(pilot.corpus),
        "--arm",
        arm,
        "--presentation",
        presentation,
        "--max-searches",
        "4",
        "--model",
        model,
        "--trace",
        str(trace_path),
        "--event-log",
        str(events),
        question,
    ]
    if not trace_path.exists():
        for attempt in range(1, 3):
            pilot.guard()
            ran = subprocess.run(opts, cwd=REPO, env=clean_env(), capture_output=True, text=True, timeout=330)
            (folder / f"stderr-{attempt}.txt").write_text(ran.stderr)
            if trace_path.exists():
                save(folder / "attempt.json", {"attempt": attempt, "exitCode": ran.returncode})
                break
            if events.exists():
                events.replace(folder / f"events-failed-{attempt}.jsonl")
            if attempt == 2:
                raise RuntimeError(f"Native client failed twice for {slug(job)}: {ran.stderr[-350:]}")
            time.sleep(1)
    t = load(trace_path)
    assert t["question"] == question and t["arm"] == arm and t["model"] == model and t["presentation"] == presentation
    assert t["eventsSHA256"] == digest(events.read_bytes()) and t["session"]
    packets = [(c, evidence(c)) for c in t["calls"]]
    observations = [
        {"name": c["tool"], "arguments": c["arguments"], "result": canonical(p)} for c, p in packets if p is not None
    ]
    assert 1 <= len(observations) <= 4
    item = {
        "id": q,
        "arm": config,
        "repeat": rep,
        "question": question,
        "answer": t["answer"],
        "observations": observations,
    }
    for o in observations:
        check_source_values(o["result"]["sources"], pilot.corpus)
    save(pilot.work / "answers" / (slug(job) + ".json"), item)


def publish(args, jobs, seal):
    verifiers = {k: RetrievalServer(args.corpus, *CONFIGS[k]) for k in args.configs}
    rows, sessions, instruction_groups, reviews = [], set(), {}, {}
    for model in args.models:
        work = args.work / model
        configure_model(JUDGE)
        reviews[model] = verification_receipts(work / "reviews")
        for job in jobs:
            q, config, rep = job
            d = work / "native" / slug(job)
            t = load(d / "trace.json")
            assert t["eventsSHA256"] == digest((d / "events.jsonl").read_bytes())
            ev = [json.loads(line) for line in (d / "events.jsonl").read_text().splitlines() if line.startswith("{")]
            assert [v["thread_id"] for v in ev if v["type"] == "thread.started"] == [t["session"]]
            assert t["session"] not in sessions
            sessions.add(t["session"])
            assert [v["usage"] for v in ev if v["type"] == "turn.completed"] == [t["usage"]]
            items = [v["item"] for v in ev if v["type"] == "item.completed"]
            for it in items:
                if it["type"] == "error":
                    assert "Falling back from WebSockets to HTTPS transport" in it["message"]
                else:
                    assert it["type"] in {"reasoning", "agent_message", "mcp_tool_call", "plan"}
            mcp = [it for it in items if it["type"] == "mcp_tool_call"]
            assert len(mcp) == len(t["calls"]) and all(it["server"] == "section_library" for it in mcp)
            assert [it["text"] for it in items if it["type"] == "agent_message"][-1] == t["answer"]
            assert instruction_groups.setdefault(q, t["promptSHA256"]) == t["promptSHA256"]
            calls = []
            for it, c in zip(mcp, t["calls"], strict=True):
                assert all(it.get(k) == v for k, v in c.items()) and c["tool"] == "search_passages"
                pkt = evidence(c)
                if pkt is None:
                    calls.append({"arguments": c["arguments"], "error": True})
                    continue
                expected = verifiers[config].call(c["tool"], c["arguments"])
                assert pkt == expected
                canon = canonical(pkt)
                calls.append(
                    {
                        "arguments": c["arguments"],
                        "packetSHA256": digest(encode(pkt).encode()),
                        "sources": [s["citation"] for s in canon["sources"]],
                        "visiblePacketTokens": len(TOKENIZER.encode(encode(pkt), disallowed_special=())),
                    }
                )
            grade = load(work / "reviews" / opaque(job) / "final.json")
            rows.append(
                {
                    "id": q,
                    "config": config,
                    "repeat": rep,
                    "model": model,
                    "question": t["question"],
                    "answer": t["answer"],
                    "pass": grade["pass"],
                    "grade": grade["grade"],
                    "calls": calls,
                    "elapsedSeconds": t["wallSeconds"],
                    "usage": t["usage"],
                    "eventsSHA256": t["eventsSHA256"],
                    "nativeCitationIssue": t["citationIssue"],
                    "nativeAttempts": load(d / "attempt.json")["attempt"],
                }
            )
    by = {}
    for m in args.models:
        by[m] = {}
        for c in args.configs:
            group = [r for r in rows if r["model"] == m and r["config"] == c]
            usage = Counter()
            for r in group:
                usage.update(r["usage"])
            by[m][c] = {
                "trials": len(group),
                "strictPasses": sum(r["pass"] for r in group),
                "usage": dict(usage),
                "medianSeconds": round(median(r["elapsedSeconds"] for r in group), 3),
                "totalSearches": sum(len(r["calls"]) for r in group),
                "visiblePacketTokens": sum(call.get("visiblePacketTokens", 0) for r in group for call in r["calls"]),
            }
    save(
        args.output,
        {
            "study": args.name,
            "freeze": seal,
            "byModel": by,
            "trials": rows,
            "sourceAndSessionReplay": True,
            "verifiedReviewReceipts": reviews,
            "azureSpendUSD": 0,
        },
    )
    for m, g in by.items():
        print(m, {k: v["strictPasses"] for k, v in g.items()})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=("freeze", "all", "publish"))
    for flag in ("study", "work", "output", "protocol", "quota-state"):
        ap.add_argument("--" + flag, type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--model", choices=MODELS, default=MODELS[0])
    ap.add_argument("--models", nargs="+", choices=MODELS, default=list(MODELS))
    ap.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--repeats", type=int, choices=(1, 2), default=1)
    ap.add_argument("--until", type=datetime.fromisoformat, required=True)
    args = ap.parse_args()
    if args.until.tzinfo is None or args.work.resolve().is_relative_to(REPO):
        ap.error("Use a private work directory and timezone-aware deadline")
    args.work = args.work.resolve()
    args.corpus = args.study / "corpus"
    args.questions = args.study / "evaluation/questions.json"
    args.gold = args.study / "evaluation/gold.json"
    args.descriptions, args.seal, args.followup_budget, args.module = args.work / "unused.json", "freeze.json", 3, None
    seal = seal_inputs(args)
    path = args.work / "freeze.json"
    if args.stage == "freeze" and not path.exists():
        save(path, seal)
    assert load(path) == seal
    jobs = list(
        itertools.product(sorted(q["id"] for q in load(args.questions)), args.configs, range(1, args.repeats + 1))
    )
    random.Random(34001).shuffle(jobs)
    if args.stage == "publish":
        publish(args, jobs, seal)
    elif args.stage == "all":
        check_login()
        args.work = args.work / args.model
        pilot = ContextPilot(args, "context")
        pilot.guard(True)
        pilot.parallel_map(lambda j: answer(pilot, j, args.model), jobs)
        configure_model(JUDGE)
        pilot.gold = {q["id"]: q for q in load(args.gold)}
        pilot.parallel_map(pilot.grade, jobs)
        pilot.guard(True)


if __name__ == "__main__":
    main()
