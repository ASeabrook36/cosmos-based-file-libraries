"""Freeze and run a counterbalanced, quota-authenticated search/outline/read experiment."""

import argparse
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

import tiktoken

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
import quota_cli as qc  # noqa: E402

FIXTURE = HERE / "fixture"
WORK = Path("/private/tmp/fli-structure-visibility-20261204")
RECORD = ROOT / "records/local-structure-visibility-trials-20261204.json"
ARMS = ("flat", "structure")
MODEL = "gpt-6-luna"
FOLLOWUPS = 3
SEED = 20261204
USAGE_CEILING = 90
COMMON = (
    "Answer the library question accurately using the original sources. The first search has already run. "
    "You may answer immediately or use the advertised tools to find more evidence. "
    "Look for the applicable scope, exceptions and edition when they matter. Use only returned source text for factual "
    "claims. Cite the original document name and line range beside each substantive claim. "
    "If the evidence is insufficient, state what cannot be established. Answer the user concisely. "
    "Only one action can be issued at a time. Provide the action and arguments in the supplied JSON. "
    "Use an empty string for unused text arguments and zero for unused integers."
)
ACTION = qc.field_schema(
    {
        "type": {"type": "string", "enum": ["answer", "search", "outline", "read"]},
        "query": {"type": "string"},
        "scope": {"type": "string"},
        "id": {"type": "string"},
        "cursor": {"type": "integer"},
        "start_line": {"type": "integer"},
        "max_tokens": {"type": "integer"},
        "answer": {"type": "string"},
    }
)
FINAL = qc.field_schema({"answer": {"type": "string"}})
TOKENIZER = tiktoken.get_encoding("cl100k_base")


def digest_obj(value):
    return qc.digest(qc.encode(value).encode())


def read_json(path):
    return qc.load(path)


def key(job):
    return f"{job['repeat']}-{job['arm']}-{job['id']}"


def schedule(questions):
    rng = random.Random(SEED)
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"[A-Za-z0-9_-]+", k) for k in ids)
    rng.shuffle(ids)
    order = {k: ARMS[:: 1 if i % 2 == 0 else -1] for i, k in enumerate(ids)}
    return [
        {"id": k, "arm": arm, "repeat": repeat}
        for repeat, plans in ((1, ids), (2, reversed(ids)))
        for k in plans
        for arm in (order[k] if repeat == 1 else reversed(order[k]))
    ]


def freeze(work):
    from reader import TOOL_SCHEMA, Library

    questions = read_json(FIXTURE / "evaluation/questions.json")
    assert len(questions) >= 12
    files = [Path(__file__), HERE / "reader.py", Path(qc.__file__), HERE / "protocol.md"]
    files += [
        ROOT / "src/fli/chunking.py",
        ROOT / "src/fli/structure_lab.py",
        ROOT / "src/fli_demo/section_discovery.py",
    ]
    files.extend(sorted(p for p in FIXTURE.rglob("*") if p.is_file() and "__pycache__" not in p.parts))
    common = {
        "instructions": COMMON,
        "model": MODEL,
        "reasoning": "medium",
        "decisionSchema": ACTION,
        "finalSchema": FINAL,
        "maxFollowups": FOLLOWUPS,
        "seed": SEED,
        "quotaGuardUsedPercent": USAGE_CEILING,
        "pythonVersion": sys.version.split()[0],
        "tiktokenVersion": version("tiktoken"),
    }
    openings = {arm: {} for arm in ARMS}
    with closing(Library(FIXTURE / "corpus")) as lib:
        for q in questions:
            for arm in ARMS:
                openings[arm][q["id"]] = lib.call(arm, "search", {"query": q["question"]})
            a, b = (openings[arm][q["id"]] for arm in ARMS)
            assert a["evidence"] == b["evidence"] and a["hits"] == b["hits"], q["id"]
    seal = {
        "files": {str(p.relative_to(ROOT)): qc.digest(p.read_bytes()) for p in files},
        "protocol": common,
        "tools": TOOL_SCHEMA,
        "questions": questions,
        "schedule": schedule(questions),
        "openings": openings,
    }
    path = work / "freeze.json"
    if path.exists():
        assert read_json(path) == seal
    else:
        qc.save(path, seal)
    return seal


def prompt_for(question, tools, initial, operations):
    return (
        COMMON
        + "\n"
        + qc.encode(
            {
                "question": question,
                "tools": tools,
                "remainingToolRequests": FOLLOWUPS - len(operations),
                "initialSearchResult": initial,
                "history": operations,
            }
        )
    )


def action_for(choice):
    name = choice.get("type", "answer")
    if name == "answer":
        return name, {"answer": choice["answer"]}
    keys = {"search": ("query", "scope"), "outline": ("scope", "cursor"), "read": ("id", "start_line", "max_tokens")}[
        name
    ]
    return name, {k: choice[k] for k in keys if choice[k] != "" and choice[k] != 0}


def perform(lib, arm, name, args):
    try:
        return lib.call(arm, name, args)
    except ValueError as exc:
        return {"view": f"Request error: {exc}", "evidence": [], "hits": [], "error": True}


def meter(work):
    reading = qc.rate_limits()
    windows = [w["usedPercent"] for w in (reading["primary"], reading["secondary"]) if w]
    if (
        reading.get("limitId") != "codex"
        or reading.get("spendControlReached") is not False
        or not windows
        or not all(isinstance(v, (int, float)) and 0 <= v < USAGE_CEILING for v in windows)
    ):
        raise RuntimeError("Included-quota guard stopped before the next model request")
    qc.save(work / "meter" / f"{time.time_ns()}.json", reading)
    return reading


def model_env():
    return {k: v for k, v in qc.clean_env().items() if not k.endswith(("_API_KEY", "_ACCESS_TOKEN", "_AUTH_TOKEN"))}


def events(path):
    ev = [json.loads(line) for line in path.read_text().splitlines() if line.startswith("{")]
    qc.verify_events(ev)
    return ev


def seconds_ns():
    return time.perf_counter_ns()


def millis(value):
    return value / 1_000_000


def call_model(work, folder, prompt, schema, *, model=MODEL):
    """Persist every physical attempt. Only failures with no completed turn may be retried."""
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "input.txt").write_text(prompt)
    qc.save(folder / "schema.json", schema)
    attempts = []
    excluded = 0
    for n in (1, 2, 3):
        start = seconds_ns()
        meter(work)
        excluded += seconds_ns() - start
        out = folder / f"reply-{n}.json"
        evpath = folder / f"events-{n}.jsonl"
        cmd = ["codex", "--no-daemon", "-a", "never"]
        for switch in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
            cmd.extend(["--disable", switch])
        cmd += [
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "-s",
            "read-only",
            "-m",
            model,
            "-c",
            'forced_login_method="chatgpt"',
            "-c",
            'model_provider="openai"',
            "-c",
            'web_search="disabled"',
            "-c",
            'model_reasoning_effort="medium"',
            "-C",
            str(work / "neutral"),
            "--json",
            "--output-schema",
            str(folder / "schema.json"),
            "-o",
            str(out),
            "-",
        ]
        started = seconds_ns()
        with evpath.open("x") as stdout, (folder / f"errors-{n}.txt").open("x") as stderr:
            try:
                rc = subprocess.run(
                    cmd, input=prompt, text=True, env=model_env(), stdout=stdout, stderr=stderr, timeout=210
                ).returncode
            except subprocess.TimeoutExpired:
                rc = 124
        elapsed = seconds_ns() - started
        ev = events(evpath)
        done = [e for e in ev if e["type"] == "turn.completed"]
        attempt = {
            "n": n,
            "returnCode": rc,
            "elapsedMs": millis(elapsed),
            "eventsSHA256": qc.digest(evpath.read_bytes()),
            "completedTurns": len(done),
        }
        attempts.append(attempt)
        qc.save(folder / f"attempt-{n}.json", attempt)
        if done:
            if len(done) != 1 or not out.is_file() or rc:
                raise RuntimeError("Completed model turn without a normal session result; inspect private trace")
            choice = read_json(out)
            threads = [e["thread_id"] for e in ev if e["type"] == "thread.started"]
            messages = [
                e["item"]["text"] for e in ev if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
            ]
            assert len(threads) == 1 and choice == json.loads(messages[-1])
            assert set(choice) == set(schema["required"])
            rec = {
                "thread": threads[0],
                "model": model,
                "reasoning": "medium",
                "attempts": attempts,
                "inputSHA256": qc.digest(prompt.encode()),
                "schemaSHA256": digest_obj(schema),
                "outputSHA256": qc.digest(out.read_bytes()),
                "decision": choice,
                "usage": done[0]["usage"],
            }
            qc.save(folder / "receipt.json", rec)
            return rec, excluded
        errors = " ".join(
            str(e.get("message", e.get("error", ""))) for e in ev if e["type"] in ("turn.failed", "error")
        )
        if any(s in errors.lower() for s in ("usage limit", "credit limit", "insufficient quota", "out of credits")):
            raise RuntimeError("Included quota exhausted")
        if n < 3:
            time.sleep(n + 1)
    failed = {
        "thread": None,
        "model": model,
        "reasoning": "medium",
        "attempts": attempts,
        "inputSHA256": qc.digest(prompt.encode()),
        "schemaSHA256": digest_obj(schema),
        "decision": None,
        "usage": {},
        "failure": "transport_exhausted",
    }
    qc.save(folder / "receipt.json", failed)
    return failed, excluded


def timepoint(start, excluded):
    wall = seconds_ns() - start
    return {"wallElapsedMs": millis(wall), "elapsedMs": millis(wall - excluded)}


def visible_tokens(packet):
    return len(TOKENIZER.encode(packet["view"], disallowed_special=()))


def run_one(work, lib, seal, job):
    path = work / "trials" / key(job)
    target = path / "trace.json"
    if target.is_file():
        return
    path.mkdir(parents=True, exist_ok=True)
    partial = path / "checkpoint.json"
    if partial.is_file():
        row = read_json(partial)
        # A stopped process cannot supply a continuous latency measurement. Keep its observed first turns.
        # Refuse to silently discard a completed turn between writing its model receipt and its checkpoint.
        next_number = len(row["decisions"]) + 1
        pending = path / "decisions" / f"{next_number:02d}"
        for evpath in pending.glob("events-*.jsonl"):
            if any(e["type"] == "turn.completed" for e in events(evpath)):
                raise RuntimeError(f"Completed turn after last checkpoint at {key(job)}; retain its events and recover")
        row["status"] = "interrupted"
        qc.save(target, row)
        print("retained interrupted timed trial", key(job), flush=True)
        return
    q = next(x["question"] for x in seal["questions"] if x["id"] == job["id"])
    expected = seal["openings"][job["arm"]][job["id"]]
    elapsed_quota = 0
    usage = Counter()
    ops, decisions, observations = [], [], []
    started = seconds_ns()
    row = {
        **job,
        "model": MODEL,
        "question": q,
        "observations": observations,
        "decisions": decisions,
        "answer": "",
        "status": "in_progress",
        "totalUsage": {},
        "attemptCount": 0,
    }
    args = {"query": q}
    name = "search"
    while True:
        opened = seconds_ns()
        packet = perform(lib, job["arm"], name, args)
        delivered = timepoint(started, elapsed_quota)
        obs = {
            "name": name,
            "arguments": args,
            "packet": packet,
            "visibleTokens": visible_tokens(packet),
            "usageToIssue": dict(usage),
            "modelCallIndex": len(decisions),
            "localReadMs": delivered["wallElapsedMs"] - millis(opened - started),
            **delivered,
        }
        observations.append(obs)
        row.update(totalElapsedMs=obs["elapsedMs"], wallElapsedMs=obs["wallElapsedMs"])
        qc.save(partial, row)
        if len(observations) == 1:
            assert packet == expected
        else:
            ops.append({"action": {"name": name, "arguments": args}, "result": packet["view"]})
        prompt = prompt_for(q, seal["tools"], expected["view"], ops)
        schema = FINAL if len(ops) == FOLLOWUPS else ACTION
        receipt, excluded = call_model(work, path / "decisions" / f"{len(decisions) + 1:02d}", prompt, schema)
        elapsed_quota += excluded
        usage.update(receipt["usage"])
        decisions.append({**receipt, **timepoint(started, elapsed_quota)})
        row.update(
            totalUsage=dict(usage),
            totalElapsedMs=decisions[-1]["elapsedMs"],
            wallElapsedMs=decisions[-1]["wallElapsedMs"],
            attemptCount=row["attemptCount"] + len(receipt["attempts"]),
        )
        if receipt.get("failure"):
            row["status"] = receipt["failure"]
            break
        name, args = action_for(receipt["decision"])
        if name == "answer":
            row.update(answer=args["answer"], status="completed")
            break
        qc.save(partial, row)
    qc.save(target, row)
    print("completed", key(job), len(observations), round(row["totalElapsedMs"] / 1000, 2), flush=True)


def verify_row(lib, seal, row, work=None):
    arm = row["arm"]
    observations = row["observations"]
    assert 1 <= len(observations) <= FOLLOWUPS + 1
    assert len(observations) - len(row["decisions"]) in ((0, 1) if row["status"] == "interrupted" else (0,))
    usage = Counter()
    ops = []
    name, args = "search", {"query": row["question"]}
    previous = 0
    for idx, obs in enumerate(observations):
        assert (name, args) == (obs["name"], obs["arguments"])
        packet = perform(lib, arm, name, args)
        assert packet == obs["packet"] and obs["visibleTokens"] == visible_tokens(packet)
        other = perform(lib, next(a for a in ARMS if a != arm), name, args)
        assert (packet["hits"], packet["evidence"]) == (other["hits"], other["evidence"])
        if name != "search":
            assert packet == other
        assert obs["elapsedMs"] >= previous and obs["wallElapsedMs"] >= obs["elapsedMs"]
        assert dict(usage) == obs["usageToIssue"] and obs["modelCallIndex"] == idx
        if idx:
            ops.append({"action": {"name": name, "arguments": args}, "result": packet["view"]})
        else:
            assert packet == seal["openings"][arm][row["id"]]
        if idx == len(row["decisions"]):
            assert row["status"] == "interrupted"
            previous = obs["elapsedMs"]
            break
        choice = row["decisions"][idx]
        assert choice["wallElapsedMs"] >= choice["elapsedMs"] >= obs["elapsedMs"]
        prompt = prompt_for(row["question"], seal["tools"], observations[0]["packet"]["view"], ops)
        schema = FINAL if idx == FOLLOWUPS else ACTION
        assert choice["inputSHA256"] == qc.digest(prompt.encode())
        assert choice["schemaSHA256"] == digest_obj(schema)
        if work:
            folder = work / "trials" / key(row) / "decisions" / f"{idx + 1:02d}"
            checks = read_json(folder / "receipt.json")
            assert all(choice[k] == v for k, v in checks.items())
            assert prompt == (folder / "input.txt").read_text() and schema == read_json(folder / "schema.json")
            for n, a in enumerate(choice["attempts"], 1):
                evpath = folder / f"events-{n}.jsonl"
                assert a == read_json(folder / f"attempt-{n}.json") and a["eventsSHA256"] == qc.digest(
                    evpath.read_bytes()
                )
                ev = events(evpath)
                done = [e["usage"] for e in ev if e["type"] == "turn.completed"]
                if n < len(choice["attempts"]) or choice.get("failure"):
                    assert not done
                else:
                    assert done == [choice["usage"]]
                    assert [e["thread_id"] for e in ev if e["type"] == "thread.started"] == [choice["thread"]]
                    output = folder / f"reply-{n}.json"
                    assert (
                        choice["outputSHA256"] == qc.digest(output.read_bytes())
                        and read_json(output) == choice["decision"]
                    )
        if choice.get("failure"):
            assert choice["failure"] == row["status"] and idx == len(observations) - 1
        else:
            name, args = action_for(choice["decision"])
        usage.update(choice["usage"])
        previous = choice["elapsedMs"]
    if row["status"] == "completed":
        assert name == "answer" and args["answer"] == row["answer"]
    else:
        assert row["answer"] == ""
    assert dict(usage) == row["totalUsage"]
    assert previous == row["totalElapsedMs"]


def main():
    from reader import Library

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "run", "publish", "replay"])
    p.add_argument("--work", type=Path, default=WORK)
    p.add_argument("--record", type=Path, default=RECORD)
    p.add_argument("--expect-freeze")
    opts = p.parse_args()
    work = opts.work.resolve()
    if opts.stage == "replay":
        rec = read_json(opts.record)
        seal = rec["freeze"]
        for f, h in seal["files"].items():
            assert qc.digest((ROOT / f).read_bytes()) == h
        assert rec["freezeSHA256"] == digest_obj(seal)
    else:
        work.mkdir(parents=True, exist_ok=True)
        seal = freeze(work)
    signature = digest_obj(seal)
    print("seal", signature, flush=True)
    if opts.stage == "freeze":
        return
    if opts.stage == "run":
        if opts.expect_freeze != signature:
            p.error("Live runs require the preapproved freeze digest")
        qc.check_login()
        meter(work)
        (work / "neutral").mkdir(exist_ok=True)
    rows = []
    with closing(Library(FIXTURE / "corpus")) as lib:
        for i, job in enumerate(seal["schedule"]):
            if opts.stage == "run":
                run_one(work, lib, seal, job)
                continue
            if opts.stage == "publish":
                row = read_json(work / "trials" / key(job) / "trace.json")
            else:
                row = rec["trials"][i]
            assert all(row[k] == v for k, v in job.items())
            verify_row(lib, seal, row, work if opts.stage == "publish" else None)
            rows.append(row)
    if opts.stage == "run":
        return
    threads = [d["thread"] for r in rows for d in r["decisions"] if d["thread"]]
    assert len(threads) == len(set(threads))
    if opts.stage == "publish":
        qc.save(opts.record, {"freezeSHA256": signature, "freeze": seal, "trials": rows})
    print("verified", len(rows), "trials", len(threads), "model turns", flush=True)


if __name__ == "__main__":
    main()
