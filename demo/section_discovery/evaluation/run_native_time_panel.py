"""Run and audit a paired native MCP comparison for the optional source-compiled IANA tool."""

import argparse
import json
import random
import shutil
import sys
from collections import Counter
from datetime import datetime
from itertools import product
from pathlib import Path
from statistics import median

from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_table_panel import verify_native
from run_pilot import HERE, REPO, check_source_values, opaque, slug
from run_source_context import JUDGE, MODELS, ContextPilot, configure_model
from score_pilot import TOKENIZER, verification_receipts

from fli_demo.tz_mcp import TimeServer

sys.path.insert(0, str(REPO / "scripts"))
from ask_time_library import TEMPLATE, run  # noqa: E402

CONFIGS = ("search", "computation")


class TimePilot(ContextPilot):
    def judge(self, job, index, item, folder):
        self.local.verified = [
            {
                "calculation": o["result"]["calculation"],
                "originalSources": [r["citation"] for r in o["result"]["sources"]],
            }
            for o in item["observations"]
            if o["result"].get("kind") == "computed_time"
        ]
        return super().judge(job, index, item, folder)

    def model(self, prompt, schema, folder):
        if folder.name.startswith("judge-"):
            prefix, body = prompt.rsplit("\n", 1)
            packet = json.loads(body)
            packet["verifiedDerivationsDeliveredWithSources"] = self.local.verified
            prompt = (
                prefix + "\nA verified mathematical derivation ties the computed result to its original source lines. "
                "Accept a correct, responsive answer if its actual citations identify the relevant source for that "
                "derivation. The receipt supplements the original material without replacing the requirement "
                "to cite it. "
                "A reader can also derive results manually from the cited records.\n" + encode(packet)
            )
        return super().model(prompt, schema, folder)


def sources(args):
    m = load(args.study / "evaluation/manifest.json")
    assert m["documents"] == {p.name: digest(p.read_bytes()) for p in args.corpus.glob("*.md")}
    assert m["goldSHA256"] == digest(args.gold.read_bytes()) and m["questionsSHA256"] == digest(
        args.questions.read_bytes()
    )
    files = [
        Path(__file__),
        HERE / "run_native_table_panel.py",
        HERE / "run_native_context.py",
        HERE / "run_source_context.py",
        HERE / "run_pilot.py",
        HERE / "run_hard.py",
        HERE / "quota_cli.py",
        HERE / "score_pilot.py",
        REPO / "scripts/ask_time_library.py",
        REPO / "scripts/ask_table_library.py",
        REPO / "scripts/ask_section_library.py",
        REPO / "demo/source_context/native-time-protocol.md",
        args.study / "provenance/compute-sources.json",
        args.study / "provenance/line-map.json",
        REPO / "demo/source_context/evaluation/benchmark_tz_compute.py",
        REPO / "src/fli_demo/section_discovery.py",
        REPO / "src/fli_demo/source_context.py",
        REPO / "src/fli_demo/source_context_mcp.py",
        REPO / "src/fli_demo/source_context_dates.py",
        REPO / "src/fli_demo/section_mcp.py",
        *(REPO / "src/fli_demo" / (f + ".py") for f in ("tz_source", "tz_compute", "tz_mcp")),
    ]
    return {
        "corpusManifest": m,
        "modelTiers": list(MODELS),
        "configurations": list(CONFIGS),
        "promptTemplate": TEMPLATE,
        "attemptsPerCell": 1,
        "successfulCallCap": 4,
        "until": args.until.isoformat(),
        "zicSHA256": digest(Path(args.zic).read_bytes()),
        "files": {str(f.relative_to(REPO)): digest(f.read_bytes()) for f in files},
    }


def semantic(packet):
    if packet.get("kind") != "computed_time":
        return digest(encode(packet).encode())
    r = packet["receipt"]
    logical = {
        "calculation": packet["calculation"],
        "sources": packet["sources"],
        "receipt": {k: v for k, v in r.items() if k not in {"compilerSHA256", "computationSHA256"}},
    }
    return digest(encode(logical).encode())


def normal_calls(t, args, config):
    verifier = TimeServer(args.study, config == "computation", args.zic, 4)
    obs = []
    report = []
    for c in t["calls"]:
        packet = evidence(c)
        action = {"tool": c["tool"], "arguments": c["arguments"], "status": c["status"]}
        if packet is None:
            try:
                verifier.call(c["tool"], c["arguments"])
            except (KeyError, ValueError) as reason:
                action["rejection"] = str(reason)
            action["nativeError"] = c["error"] or (c["result"] or {}).get("content")
        else:
            assert packet == verifier.call(c["tool"], c["arguments"])
            check_source_values(packet["sources"], args.corpus)
            action.update(
                packetSHA256=digest(encode(packet).encode()),
                semanticSHA256=semantic(packet),
                sourceCitations=[r["citation"] for r in packet["sources"]],
                visiblePacketTokens=len(TOKENIZER.encode(encode(packet), disallowed_special=())),
            )
            if packet.get("kind") == "computed_time":
                action["calculation"] = packet["calculation"]
                action["computationSHA256"] = packet["receipt"]["computationSHA256"]
            obs.append({"name": c["tool"], "arguments": c["arguments"], "result": packet})
        report.append(action)
    return obs, report


def acquire(pilot, args, job):
    q, c, _ = job
    d = pilot.work / "native" / slug(job)
    question = pilot.questions_by_id[q]
    if not (d / "trace.json").exists():
        pilot.guard()
        run(args.study, c == "computation", args.zic, args.model, question, d)
    t = verify_native(d, question, c, args.model)
    obs, _ = normal_calls(t, args, c)
    save(
        pilot.work / "answers" / (slug(job) + ".json"),
        {"id": q, "question": question, "arm": c, "repeat": 1, "answer": t["answer"], "observations": obs},
    )
    print("completed", q, c, args.model, t["attemptStatus"], len(obs), flush=True)


def publish(args, jobs, seal):
    trials = []
    reviews = {}
    seen = set()
    for model in MODELS:
        work = args.work / model
        configure_model(JUDGE)
        reviews[model] = verification_receipts(work / "reviews")
        for job in jobs:
            q, c, _ = job
            item = load(work / "answers" / (slug(job) + ".json"))
            t = verify_native(work / "native" / slug(job), item["question"], c, model)
            if t["session"]:
                assert t["session"] not in seen
                seen.add(t["session"])
            _, calls = normal_calls(t, args, c)
            g = load(work / "reviews" / opaque(job) / "final.json")
            trials.append(
                {
                    "id": q,
                    "config": c,
                    "model": model,
                    "question": t["question"],
                    "answer": t["answer"],
                    "pass": bool(
                        t["attemptStatus"] == "completed"
                        and t["evidenceCalls"]
                        and not t["citationIssue"]
                        and g["pass"]
                    ),
                    "grade": g["grade"],
                    "adjudicated": g["adjudicated"],
                    "attemptStatus": t["attemptStatus"],
                    "citationIssue": t["citationIssue"],
                    "errors": t["errors"],
                    "elapsedSeconds": t["elapsedSeconds"],
                    "usage": t["usage"],
                    "eventsSHA256": t["eventsSHA256"],
                    "promptSHA256": t["promptSHA256"],
                    "sessionSHA256": digest(t["session"].encode()) if t["session"] else None,
                    "tools": calls,
                }
            )
    by = {}
    for model in MODELS:
        by[model] = {}
        for c in CONFIGS:
            group = [v for v in trials if (v["model"], v["config"]) == (model, c)]
            usage = Counter()
            calls = Counter()
            for t in group:
                usage.update(t["usage"])
                calls.update(k["tool"] for k in t["tools"])
            by[model][c] = {
                "trials": len(group),
                "strictPasses": sum(t["pass"] for t in group),
                "allRequestedFactsCorrect": sum(
                    all(v["correct"] for v in t["grade"]["claims"]) and not t["grade"]["materialExtra"] for t in group
                ),
                "usage": dict(usage),
                "toolCounts": dict(calls),
                "medianSeconds": median(t["elapsedSeconds"] for t in group),
                "sessionsUsingComputation": sum(any(k["tool"] == "convert_time" for k in t["tools"]) for t in group),
                "visiblePacketTokens": sum(k.get("visiblePacketTokens", 0) for t in group for k in t["tools"]),
            }
    save(
        args.output,
        {
            "study": "Domain-specific IANA computation MCP development panel",
            "freeze": seal,
            "byModel": by,
            "nativeSessions": len(seen),
            "trials": trials,
            "verifiedBlindJudgeReceipts": reviews,
            "azureSpendUSD": 0,
        },
    )
    print(encode(by))


def replay_report(args):
    r = load(args.output)
    n = 0
    exact = 0
    for t in r["trials"]:
        srv = TimeServer(args.study, t["config"] == "computation", args.zic, 4)
        assert digest((TEMPLATE + t["question"]).encode()) == t["promptSHA256"]
        for k in t["tools"]:
            if "packetSHA256" in k:
                p = srv.call(k["tool"], k["arguments"])
                assert semantic(p) == k["semanticSHA256"]
                check_source_values(p["sources"], args.corpus)
                n += 1
                exact += digest(encode(p).encode()) == k["packetSHA256"]
            elif k.get("rejection"):
                try:
                    srv.call(k["tool"], k["arguments"])
                except (ValueError, KeyError) as exc:
                    assert str(exc) == k["rejection"]
                else:
                    raise ValueError("Stale error receipt")
    print(f"Replayed {n} semantically identical packets, including {exact} byte-identical packets.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for name in ("study", "work", "output", "quota-state"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--model", choices=MODELS, default=MODELS[0])
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--zic", default="zic")
    p.add_argument("--until", required=True, type=datetime.fromisoformat)
    a = p.parse_args()
    assert a.until.tzinfo and 1 <= a.workers <= 8 and not a.work.resolve().is_relative_to(REPO)
    a.zic = shutil.which(a.zic)
    assert a.zic
    a.study = a.study.resolve()
    a.work = a.work.resolve()
    a.corpus = a.study / "corpus"
    a.questions = a.study / "evaluation/questions.json"
    a.gold = a.study / "evaluation/gold.json"
    a.seal = "freeze.json"
    a.followup_budget = 3
    a.module = None
    a.descriptions = a.work / "unused.json"
    if a.stage == "replay":
        replay_report(a)
        return
    freeze = sources(a)
    f = a.work / "freeze.json"
    if a.stage == "freeze" and not f.exists():
        save(f, freeze)
    assert load(f) == freeze
    jobs = list(product(sorted(v["id"] for v in load(a.questions)), CONFIGS, [1]))
    random.Random(24091).shuffle(jobs)
    if a.stage == "publish":
        publish(a, jobs, freeze)
    elif a.stage == "all":
        check_login()
        a.work = a.work / a.model
        pilot = TimePilot(a, "context")
        pilot.guard(True)
        pilot.parallel_map(lambda j: acquire(pilot, a, j), jobs)
        configure_model(JUDGE)
        pilot.gold = {q["id"]: q for q in load(a.gold)}
        pilot.parallel_map(pilot.grade, jobs)
        pilot.guard(True)


if __name__ == "__main__":
    main()
