"""Prospectively compare two native citation interfaces for the smaller time-library reader."""

import argparse
import itertools
import random
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_time_panel import TimePilot
from run_pilot import HERE, REPO, check_source_values, opaque, slug
from run_source_context import JUDGE, configure_model
from score_pilot import TOKENIZER, verification_receipts

from fli_demo.tz_receipts import ReceiptServer, resolve_answer

sys.path.insert(0, str(REPO / "scripts"))
from ask_time_receipts import TEMPLATE, read_attempt, run  # noqa: E402

ARMS = ("ordinary", "receipts")
MODEL = "gpt-6-luna"


def plan(ids):
    work = list(itertools.product(sorted(ids), ARMS, (1, 2)))
    random.Random(528061).shuffle(work)
    return work


def seal(a):
    files = [
        Path(__file__),
        HERE / "run_native_time_panel.py",
        HERE / "run_source_context.py",
        HERE / "quota_cli.py",
        REPO / "scripts/ask_time_receipts.py",
        REPO / "src/fli_demo/tz_receipts.py",
        REPO / "demo/source_context/native-time-receipt-protocol.md",
        REPO / "src/fli_demo/tz_source.py",
        REPO / "src/fli_demo/tz_compute.py",
        REPO / "src/fli_demo/tz_mcp.py",
        REPO / "scripts/ask_section_library.py",
        HERE / "score_pilot.py",
        HERE / "run_pilot.py",
        HERE / "run_hard.py",
    ]
    manifest = load(a.study / "evaluation/manifest.json")
    assert {p.name: digest(p.read_bytes()) for p in a.corpus.glob("*.md")} == manifest["documents"]
    assert (
        digest(a.gold.read_bytes()) == manifest["goldSHA256"]
        and digest(a.questions.read_bytes()) == manifest["questionsSHA256"]
    )
    return {
        "files": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files},
        "manifest": manifest,
        "sourceCertificateSHA256": digest((a.study / "provenance/compute-sources.json").read_bytes()),
        "compilerSHA256": digest(Path(a.zic).read_bytes()),
        "jobs": [list(j) for j in plan([q["id"] for q in load(a.questions)])],
        "model": MODEL,
        "judge": JUDGE,
        "prompt": TEMPLATE,
        "maxSuccessfulCalls": 4,
        "repeats": 2,
    }


def normalized_for_judges(p):
    if not p.get("resultSources"):
        return p
    calc = p["calculation"]
    return {
        **{k: v for k, v in p.items() if k != "resultSources"},
        "calculation": {
            **calc,
            "results": [{k: v for k, v in row.items() if k != "citeResult"} for row in calc["results"]],
        },
    }


def verify(a, job, question):
    _, arm, _ = job
    t = read_attempt(a.work / "native" / slug(job), question)
    assert t["question"] == question and t["model"] == MODEL and t["resultReceiptsEnabled"] == (arm == "receipts")
    server = ReceiptServer(a.study, arm == "receipts", a.zic)
    obs = []
    calls = []
    for c in t["calls"]:
        packet = evidence(c)
        action = {"tool": c["tool"], "arguments": c["arguments"], "status": c["status"]}
        if packet is None:
            try:
                server.call(c["tool"], c["arguments"])
            except (KeyError, ValueError) as exc:
                action["rejection"] = str(exc)
            action["noPacket"] = True
        else:
            assert packet == server.call(c["tool"], c["arguments"])
            check_source_values(packet["sources"], a.corpus)
            action.update(
                packetSHA256=digest(encode(packet).encode()),
                visiblePacketTokens=len(TOKENIZER.encode(encode(packet), disallowed_special=())),
                sourceCitations=[row["citation"] for row in packet["sources"]],
                resultHandles=list(packet.get("resultSources", {})),
            )
            obs.append({"name": c["tool"], "arguments": c["arguments"], "result": normalized_for_judges(packet)})
        calls.append(action)
    assert len(obs) == t["evidenceCalls"] <= 4
    return t, obs, calls


def acquire(a, pilot, job):
    q, arm, rep = job
    path = a.work / "native" / slug(job)
    question = pilot.questions_by_id[q]
    if not (path / "attempt.json").exists():
        pilot.guard()
        run(a.study, arm == "receipts", a.zic, MODEL, question, path)
    t, obs, _ = verify(a, job, question)
    save(
        a.work / "answers" / (slug(job) + ".json"),
        {"id": q, "arm": arm, "repeat": rep, "question": question, "answer": t["answer"], "observations": obs},
    )
    print("completed", slug(job), t["completed"], t["evidenceCalls"], len(t["usedReceipts"]), flush=True)


def stats(rows):
    out = {}
    for c in ARMS:
        jobs = [v for v in rows if v["config"] == c]
        u = Counter()
        for t in jobs:
            u.update(t["usage"])
        out[c] = {
            "questions": len(set(t["id"] for t in jobs)),
            "sessions": len(jobs),
            "strict": sum(t["pass"] for t in jobs),
            "factual": sum(
                bool(t["grade"]["claims"])
                and all(f["correct"] for f in t["grade"]["claims"])
                and not t["grade"]["materialExtra"]
                for t in jobs
            ),
            "usedResultHandle": sum(bool(t["usedReceipts"]) for t in jobs),
            "handlesCited": sum(len(t["usedReceipts"]) for t in jobs),
            "citationErrors": sum(bool(t["citationIssue"]) for t in jobs),
            "usedComputation": sum(
                any(k["tool"] == "convert_time" and "packetSHA256" in k for k in t["tools"]) for t in jobs
            ),
            "medianSeconds": median(t["elapsedSeconds"] for t in jobs),
            "toolCalls": sum(len(t["tools"]) for t in jobs),
            "visiblePacketTokens": sum(v.get("visiblePacketTokens", 0) for t in jobs for v in t["tools"]),
            "providerTokens": dict(u),
        }
    pair = {(x["id"], x["repeat"], x["config"]): x["pass"] for x in rows}
    out["paired"] = {"wins": [], "losses": [], "ties": []}
    for q, r in sorted({(t["id"], t["repeat"]) for t in rows}):
        a, b = pair[q, r, "ordinary"], pair[q, r, "receipts"]
        out["paired"]["ties" if a == b else "wins" if b else "losses"].append([q, r])
    return out


def publish(a, jobs):
    prompts = {q["id"]: q["question"] for q in load(a.questions)}
    configure_model(JUDGE)
    reviews = verification_receipts(a.work / "reviews")
    trials = []
    for j in jobs:
        q, arm, rep = j
        t, _, calls = verify(a, j, prompts[q])
        g = load(a.work / "reviews" / opaque(j) / "final.json")
        row = {
            k: t[k]
            for k in (
                "question",
                "rawAnswer",
                "answer",
                "usedReceipts",
                "citationIssue",
                "usage",
                "sessionSHA256",
                "evidenceCalls",
                "completed",
                "elapsedSeconds",
                "eventsSHA256",
                "promptSHA256",
            )
        }
        trials.append(
            {
                **row,
                "id": q,
                "repeat": rep,
                "config": arm,
                "model": MODEL,
                "tools": calls,
                "grade": g["grade"],
                "adjudicated": g["adjudicated"],
                "pass": bool(t["completed"] and t["evidenceCalls"] and not t["citationIssue"] and g["pass"]),
            }
        )
    entry = {
        "study": "Smaller native time reader, result-bound source citations",
        "freeze": load(a.work / "freeze.json"),
        "trials": trials,
        "byConfig": stats(trials),
        "verifiedBlindJudgeReceipts": reviews,
        "azureSpendUSD": 0,
    }
    replay(a, entry)
    save(a.output, entry)


def replay(a, report):
    assert report["freeze"] == seal(a) and report["byConfig"] == stats(report["trials"])
    assert [list((t["id"], t["config"], t["repeat"])) for t in report["trials"]] == report["freeze"]["jobs"]
    sessions = [t["sessionSHA256"] for t in report["trials"] if t["sessionSHA256"]]
    assert len(sessions) == len(set(sessions))
    n = 0
    for t in report["trials"]:
        assert digest((TEMPLATE + t["question"]).encode()) == t["promptSHA256"]
        server = ReceiptServer(a.study, t["config"] == "receipts", a.zic)
        packs = []
        for c in t["tools"]:
            if "packetSHA256" in c:
                data = server.call(c["tool"], c["arguments"])
                check_source_values(data["sources"], a.corpus)
                assert digest(encode(data).encode()) == c["packetSHA256"]
                packs.append(data)
                n += 1
            elif c.get("rejection"):
                try:
                    server.call(c["tool"], c["arguments"])
                except (ValueError, KeyError) as exc:
                    assert str(exc) == c["rejection"]
                else:
                    raise ValueError("Unexpected previously rejected native action")
        answer, used, issue = resolve_answer(t["rawAnswer"], packs)
        assert (answer, used) == (t["answer"], t["usedReceipts"]) and (not issue or issue == t["citationIssue"])
    print("Replayed", len(report["trials"]), "native prompts/answers and", n, "exact source packets", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for name in ("study", "work", "output", "quota-state"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--zic", default="zic")
    a = p.parse_args()
    a.zic = shutil.which(a.zic)
    assert a.zic and a.until.tzinfo and 1 <= a.workers <= 8 and not a.work.resolve().is_relative_to(REPO)
    a.work = a.work.resolve()
    a.study = a.study.resolve()
    a.corpus = a.study / "corpus"
    a.gold = a.study / "evaluation/gold.json"
    a.questions = a.study / "evaluation/questions.json"
    a.seal = "freeze.json"
    a.followup_budget = 3
    a.descriptions = a.work / "unused.json"
    a.module = None
    if a.stage == "replay":
        replay(a, load(a.output))
        return
    f = a.work / "freeze.json"
    if a.stage == "freeze" and not f.exists():
        save(f, seal(a))
    assert load(f) == seal(a)
    jobs = [tuple(x) for x in load(f)["jobs"]]
    if a.stage == "publish":
        publish(a, jobs)
    if a.stage == "all":
        check_login()
        pilot = TimePilot(a, "context")
        pilot.guard(True)
        pilot.parallel_map(lambda j: acquire(a, pilot, j), jobs)
        configure_model(JUDGE)
        pilot.gold = {q["id"]: q for q in load(a.gold)}
        pilot.parallel_map(pilot.grade, jobs)
        pilot.guard(True)


if __name__ == "__main__":
    main()
