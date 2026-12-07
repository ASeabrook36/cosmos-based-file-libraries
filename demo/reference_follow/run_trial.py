"""Freeze, time and replay a paired local-reference retrieval trial on included Codex quota."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from demo.structure_visibility import reader as current_reader  # noqa: E402
from demo.structure_visibility import run_trial as prior  # noqa: E402

qc = prior.qc
ARMS = ("current", "follow")
FIXTURE = HERE / "fixture"
WORK = Path("/private/tmp/fli-reference-follow-20261204")
RECORD = ROOT / "records/local-reference-follow-trials-20261204.json"
ARCHIVE = ROOT / "output/reference-follow-replay.zip"
FOLLOWUPS = prior.FOLLOWUPS
COMMON = prior.COMMON + (
    " Respond only with the requested JSON. The host will execute the selected library action. "
    "Do not invoke runtime or discovery tools yourself."
)
FINAL = prior.FINAL
MODEL = prior.MODEL
DISABLED = (
    "apps",
    "plugins",
    "shell_tool",
    "unified_exec",
    "multi_agent",
    "multi_agent_v2",
    "browser_use",
    "computer_use",
    "skill_search",
    "view_image",
    "sleep_tool",
    "workspace_dependencies",
)
OPTIONS = (
    'forced_login_method="chatgpt"',
    'model_provider="openai"',
    'web_search="disabled"',
    'model_reasoning_effort="medium"',
    "project_doc_max_bytes=0",
    "mcp_servers={}",
)
EXTRA = {"code": {"type": "string"}, "directory": {"type": "string"}}
ACTION = {
    "current": prior.ACTION,
    "follow": qc.field_schema(
        {
            **prior.ACTION["properties"],
            "type": {"type": "string", "enum": ["answer", "search", "outline", "read", "follow_reference"]},
            **EXTRA,
        }
    ),
}


def schedule(questions):
    return [{**job, "arm": {"flat": "current", "structure": "follow"}[job["arm"]]} for job in prior.schedule(questions)]


def freeze(work=None):
    from demo.reference_follow.reader import Library, tools_for

    questions = qc.load(FIXTURE / "evaluation/questions.json")
    assert len(questions) == 14
    ids = [q["id"] for q in questions]
    assert ids == [r["id"] for r in qc.load(FIXTURE / "evaluation/gold.json")]
    files = [
        Path(__file__).resolve(),
        HERE / "reader.py",
        HERE / "protocol.md",
        HERE / "server.py",
        HERE / "evaluate.py",
        ROOT / "demo/structure_visibility/score_trial.py",
        ROOT / "demo/structure_visibility/review_answers.py",
        ROOT / "src/fli_demo/section_mcp.py",
        ROOT / "src/fli_demo/section_links_mcp.py",
        ROOT / "src/fli_demo/file_library_mcp.py",
        Path(prior.__file__),
        Path(current_reader.__file__),
        Path(qc.__file__),
        ROOT / "src/fli/chunking.py",
        ROOT / "src/fli/structure_lab.py",
        ROOT / "src/fli_demo/section_discovery.py",
        *sorted(FIXTURE.rglob("*.md")),
        *sorted((FIXTURE / "evaluation").glob("*.json")),
    ]
    tool_sets = {arm: tools_for(arm) for arm in ARMS}
    assert tool_sets["current"] == current_reader.TOOL_SCHEMA
    assert tool_sets["follow"][:-1] == tool_sets["current"] and tool_sets["follow"][-1]["name"] == "follow_reference"
    openings = {a: {} for a in ARMS}
    with closing(Library(FIXTURE / "corpus")) as lib, closing(current_reader.Library(FIXTURE / "corpus")) as old:
        for q in questions:
            args = {"query": q["question"]}
            previous = old.call("structure", "search", args)
            for arm in ARMS:
                packet = lib.session(arm).call("search", args)
                assert packet == previous, (arm, q["id"])
                openings[arm][q["id"]] = packet
    seal = {
        "files": {str(p.relative_to(ROOT)): qc.digest(p.read_bytes()) for p in files},
        "protocol": {
            "instructions": COMMON,
            "model": MODEL,
            "reasoning": "medium",
            "decisionSchemas": ACTION,
            "finalSchema": FINAL,
            "maxFollowups": FOLLOWUPS,
            "seed": prior.SEED,
            "quotaGuardUsedPercent": prior.USAGE_CEILING,
            "pythonVersion": sys.version.split()[0],
            "tiktokenVersion": version("tiktoken"),
            "disabledCliFeatures": DISABLED,
            "cliOptions": OPTIONS,
        },
        "tools": tool_sets,
        "questions": questions,
        "schedule": schedule(questions),
        "openings": openings,
    }
    # JSON normalization makes the in-memory representation match the portable serialized form.
    seal = json.loads(qc.encode(seal))
    if work is not None:
        path = work / "freeze.json"
        if path.is_file():
            assert seal == qc.load(path), "Inputs have changed since the study was frozen"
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
    if choice.get("type") != "follow_reference":
        return prior.action_for(choice)
    return "follow_reference", {k: choice[k] for k in ("id", "code", "directory") if choice[k]}


def command(work, folder, number):
    cmd = ["codex", "--no-daemon", "-a", "never"]
    for feature in DISABLED:
        cmd.extend(["--disable", feature])
    cmd.extend(
        [
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "-s",
            "read-only",
            "-m",
            MODEL,
        ]
    )
    for option in OPTIONS:
        cmd.extend(["-c", option])
    cmd.extend(
        [
            "-C",
            str(work / "neutral"),
            "--json",
            "--output-schema",
            str(folder / "schema.json"),
            "-o",
            str(folder / f"reply-{number}.json"),
            "-",
        ]
    )
    return cmd


def classify(events):
    """Disallow every native action. Save its category and the original raw file; never trust its final answer."""
    try:
        qc.verify_events(events)
    except RuntimeError as exc:
        return str(exc)
    return None


def parse_events(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.startswith("{")]


def call_model(work, folder, prompt, schema):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "input.txt").write_text(prompt)
    qc.save(folder / "schema.json", schema)
    receipt = {
        "model": MODEL,
        "reasoning": "medium",
        "thread": None,
        "decision": None,
        "usage": {},
        "attempts": [],
        "inputSHA256": qc.digest(prompt.encode()),
        "schemaSHA256": prior.digest_obj(schema),
        "promptTokens": len(prior.TOKENIZER.encode_ordinary(prompt)),
    }
    excluded = 0
    for n in range(1, 4):
        before = prior.seconds_ns()
        prior.meter(work)
        excluded += prior.seconds_ns() - before
        eventpath, raw = folder / f"events-{n}.jsonl", folder / f"reply-{n}.json"
        start = prior.seconds_ns()
        with eventpath.open("x") as stdout, (folder / f"errors-{n}.txt").open("x") as stderr:
            try:
                rc = subprocess.run(
                    command(work, folder, n),
                    input=prompt,
                    env=prior.model_env(),
                    text=True,
                    stdout=stdout,
                    stderr=stderr,
                    timeout=210,
                ).returncode
            except subprocess.TimeoutExpired:
                rc = 124
        elapsed = prior.millis(prior.seconds_ns() - start)
        events = parse_events(eventpath)
        completed = [e for e in events if e["type"] == "turn.completed"]
        attempt = {
            "n": n,
            "returnCode": rc,
            "elapsedMs": elapsed,
            "eventsSHA256": qc.digest(eventpath.read_bytes()),
            "completedTurns": len(completed),
        }
        qc.save(folder / f"attempt-{n}.json", attempt)
        receipt["attempts"].append(attempt)
        unexpected = classify(events)
        if completed or unexpected:
            if len(completed) > 1:
                raise RuntimeError("More than one physical completion; retain raw trace for reconciliation")
            if completed:
                receipt["usage"] = completed[0]["usage"]
            threads = [e["thread_id"] for e in events if e["type"] == "thread.started"]
            receipt["thread"] = threads[0] if len(threads) == 1 else None
            if raw.exists():
                receipt["outputSHA256"] = qc.digest(raw.read_bytes())
            if unexpected:
                receipt.update(failure="rejected_runtime_action", incident=unexpected)
            elif not raw.exists() or rc or not receipt["thread"]:
                receipt["failure"] = "invalid_completed_turn"
            else:
                messages = [
                    e["item"]["text"]
                    for e in events
                    if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                ]
                try:
                    reply = qc.load(raw)
                    assert reply == json.loads(messages[-1]) and set(reply) == set(schema["required"])
                    for field, spec in schema["properties"].items():
                        required_type = {"string": str, "integer": int}[spec["type"]]
                        assert type(reply[field]) is required_type
                        assert "enum" not in spec or reply[field] in spec["enum"]
                    receipt["decision"] = reply
                except (IndexError, TypeError, ValueError, AssertionError):
                    receipt["failure"] = "invalid_completed_turn"
            break
        errors = " ".join(
            str(e.get("message", e.get("error", ""))) for e in events if e["type"] in ("turn.failed", "error")
        ).lower()
        if any(s in errors for s in ("usage limit", "credit limit", "insufficient quota", "out of credits")):
            raise RuntimeError("Included quota exhausted; no fallback")
        if n < 3:
            time.sleep(n + 1)
        else:
            receipt["failure"] = "transport_exhausted"
    qc.save(folder / "receipt.json", receipt)
    return receipt, excluded


def perform(session, name, args):
    try:
        return session.call(name, args)
    except ValueError as exc:
        return {"view": f"Request error: {exc}", "evidence": [], "hits": [], "error": True}


def retain_checkpoint(path):
    final, partial = path / "trace.json", path / "checkpoint.json"
    row = qc.load(partial)
    pending = path / "decisions" / f"{len(row['decisions']) + 1:02d}"
    for eventpath in pending.glob("events-*.jsonl"):
        if any(e["type"] == "turn.completed" for e in parse_events(eventpath)):
            raise RuntimeError(f"Completed turn beyond checkpoint in {path}; preserve cost and timing before resuming")
    row["status"] = "interrupted"
    qc.save(final, row)


def run_one(work, lib, seal, job):
    path = work / "trials" / prior.key(job)
    final, partial = path / "trace.json", path / "checkpoint.json"
    if final.is_file():
        return
    if partial.is_file():
        retain_checkpoint(path)
        return
    arm, qid = job["arm"], job["id"]
    q = next(q["question"] for q in seal["questions"] if q["id"] == qid)
    session = lib.session(arm)
    expected = seal["openings"][arm][qid]
    row = {
        **job,
        "question": q,
        "model": MODEL,
        "observations": [],
        "decisions": [],
        "answer": "",
        "status": "in_progress",
        "attemptCount": 0,
        "totalUsage": {},
    }
    started, excluded, usage, history = prior.seconds_ns(), 0, Counter(), []
    name, args = "search", {"query": q}
    while True:
        before = prior.seconds_ns()
        packet = perform(session, name, args)
        delivered = prior.timepoint(started, excluded)
        row["observations"].append(
            {
                "name": name,
                "arguments": args,
                "packet": packet,
                "visibleTokens": prior.visible_tokens(packet),
                "usageToIssue": dict(usage),
                "modelCallIndex": len(row["decisions"]),
                "localReadMs": delivered["wallElapsedMs"] - prior.millis(before - started),
                **delivered,
            }
        )
        row.update(totalElapsedMs=delivered["elapsedMs"], wallElapsedMs=delivered["wallElapsedMs"])
        qc.save(partial, row)
        if len(row["observations"]) == 1:
            assert packet == expected
        else:
            history.append({"action": {"name": name, "arguments": args}, "result": packet["view"]})
        prompt = prompt_for(q, seal["tools"][arm], expected["view"], history)
        schema = FINAL if len(history) == FOLLOWUPS else ACTION[arm]
        rec, delta = call_model(work, path / "decisions" / f"{len(row['decisions']) + 1:02d}", prompt, schema)
        excluded += delta
        usage.update(rec["usage"])
        point = prior.timepoint(started, excluded)
        row["decisions"].append({**rec, **point})
        row.update(
            totalElapsedMs=point["elapsedMs"],
            wallElapsedMs=point["wallElapsedMs"],
            totalUsage=dict(usage),
            attemptCount=row["attemptCount"] + len(rec["attempts"]),
        )
        if rec.get("failure"):
            row["status"] = rec["failure"]
            break
        name, args = action_for(rec["decision"])
        if name == "answer":
            row.update(answer=args["answer"], status="completed")
            break
        qc.save(partial, row)
    qc.save(final, row)
    print(
        "retained",
        prior.key(job),
        row["status"],
        len(row["observations"]),
        round(row["totalElapsedMs"] / 1000, 2),
        flush=True,
    )


def verify_raw(folder, choice, prompt, schema):
    assert (folder / "input.txt").read_text() == prompt and qc.load(folder / "schema.json") == schema
    assert all(choice[k] == v for k, v in qc.load(folder / "receipt.json").items())
    for number, attempt in enumerate(choice["attempts"], 1):
        assert attempt["n"] == number and attempt == qc.load(folder / f"attempt-{number}.json")
        path = folder / f"events-{number}.jsonl"
        assert attempt["eventsSHA256"] == qc.digest(path.read_bytes())
        events = parse_events(path)
        done = [e["usage"] for e in events if e["type"] == "turn.completed"]
        assert len(done) == attempt["completedTurns"]
        if number < len(choice["attempts"]) or choice.get("failure") == "transport_exhausted":
            assert not done and not classify(events)
            continue
        if choice.get("failure") == "rejected_runtime_action":
            assert classify(events) == choice["incident"] and done == ([choice["usage"]] if choice["usage"] else [])
        else:
            assert not classify(events) and done == [choice["usage"]]
        if choice.get("thread"):
            assert [e["thread_id"] for e in events if e["type"] == "thread.started"] == [choice["thread"]]
        if "outputSHA256" in choice:
            raw = folder / f"reply-{number}.json"
            assert qc.digest(raw.read_bytes()) == choice["outputSHA256"]
            if choice["decision"] is not None:
                assert qc.load(raw) == choice["decision"]
                messages = [
                    e["item"]["text"]
                    for e in events
                    if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                ]
                assert json.loads(messages[-1]) == choice["decision"]


def verify_row(lib, old, seal, job, row, work=None):
    assert all(row[k] == v for k, v in job.items())
    arm, qid = job["arm"], job["id"]
    q = next(q["question"] for q in seal["questions"] if q["id"] == qid)
    assert row["question"] == q and row["model"] == MODEL
    session = lib.session(arm)
    observations, decisions = row["observations"], row["decisions"]
    assert 1 <= len(observations) <= FOLLOWUPS + 1
    assert len(observations) - len(decisions) in ((0, 1) if row["status"] == "interrupted" else (0,))
    history, usage, previous = [], Counter(), 0
    name, args = "search", {"query": q}
    for index, obs in enumerate(observations):
        assert (name, args) == (obs["name"], obs["arguments"])
        packet = perform(session, name, args)
        assert packet == obs["packet"] and obs["visibleTokens"] == prior.visible_tokens(packet)
        if name != "follow_reference":
            assert prior.perform(old, "structure", name, args) == packet
        assert dict(usage) == obs["usageToIssue"] and obs["modelCallIndex"] == index
        assert obs["wallElapsedMs"] >= obs["elapsedMs"] >= previous
        previous = obs["elapsedMs"]
        if index:
            history.append({"action": {"name": name, "arguments": args}, "result": packet["view"]})
        else:
            assert packet == seal["openings"][arm][qid]
        if index == len(decisions):
            assert row["status"] == "interrupted"
            break
        choice = decisions[index]
        assert choice["wallElapsedMs"] >= choice["elapsedMs"] >= previous
        assert choice["model"] == MODEL and choice["reasoning"] == "medium"
        prompt = prompt_for(q, seal["tools"][arm], observations[0]["packet"]["view"], history)
        schema = FINAL if index == FOLLOWUPS else ACTION[arm]
        assert choice["inputSHA256"] == qc.digest(prompt.encode()) and choice["schemaSHA256"] == prior.digest_obj(
            schema
        )
        assert choice["promptTokens"] == len(prior.TOKENIZER.encode_ordinary(prompt))
        if work is not None:
            verify_raw(work / "trials" / prior.key(job) / "decisions" / f"{index + 1:02d}", choice, prompt, schema)
        if choice.get("failure"):
            assert choice["failure"] == row["status"] and choice["decision"] is None and index == len(observations) - 1
        else:
            name, args = action_for(choice["decision"])
            assert name in [r["name"] for r in seal["tools"][arm]] or name == "answer"
        usage.update(choice["usage"])
        previous = choice["elapsedMs"]
    if row["status"] == "completed":
        assert name == "answer" and args["answer"] == row["answer"]
    else:
        assert row["answer"] == ""
    assert row["totalUsage"] == dict(usage) and row["totalElapsedMs"] == previous
    assert row["attemptCount"] == sum(len(d["attempts"]) for d in decisions)


def checked_rows(seal, work=None, stored=None, partial=False):
    from demo.reference_follow.reader import Library

    rows = []
    with closing(Library(FIXTURE / "corpus")) as lib, closing(current_reader.Library(FIXTURE / "corpus")) as old:
        jobs = seal["schedule"]
        if stored is not None:
            assert 0 <= len(stored) <= len(jobs)
            jobs = jobs[: len(stored)]
        for i, job in enumerate(jobs):
            path = work / "trials" / prior.key(job) if work is not None else None
            if partial and not (path / "trace.json").is_file():
                if not (path / "checkpoint.json").is_file():
                    assert all(not (work / "trials" / prior.key(j)).exists() for j in jobs[i:])
                    break
                retain_checkpoint(path)
            row = stored[i] if stored is not None else qc.load(work / "trials" / prior.key(job) / "trace.json")
            if work is not None:
                assert row == qc.load(work / "trials" / prior.key(job) / "trace.json")
            verify_row(lib, old, seal, job, row, work)
            rows.append(row)
    threads = [d["thread"] for r in rows for d in r["decisions"] if d["thread"]]
    assert len(threads) == len(set(threads))
    return rows


WANTED = re.compile(
    r"trials/[12]-(?:current|follow)-[A-Za-z0-9_\-]+/(?:trace\.json|decisions/\d\d/"
    r"(?:input\.txt|schema\.json|receipt\.json|events-\d+\.jsonl|(?:attempt|reply)-\d+\.json))"
)


def write_archive(work, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staging = Path(temp) / "replay.zip"
        with ZipFile(staging, "w", ZIP_DEFLATED) as z:
            for p in sorted(work.rglob("*")):
                name = p.relative_to(work).as_posix()
                if name == "freeze.json" or WANTED.fullmatch(name):
                    z.write(p, name)
        staging.chmod(0o600)
        staging.replace(path)


def replay(record, archive=None):
    frozen = freeze()
    assert prior.digest_obj(record["freeze"]) == record["freezeSHA256"]
    # Runtime versions describe the historical run. Exact source reconstruction verifies portability.
    for name in ("pythonVersion", "tiktokenVersion"):
        frozen["protocol"][name] = record["freeze"]["protocol"][name]
    assert frozen == record["freeze"]
    assert record.get("unrunSlots", []) == frozen["schedule"][len(record["trials"]) :]
    if not archive:
        return checked_rows(frozen, stored=record["trials"])
    with tempfile.TemporaryDirectory() as temp, ZipFile(archive) as z:
        root = Path(temp)
        assert len(set(z.namelist())) == len(z.namelist()) and z.testzip() is None
        for member in z.namelist():
            assert member == "freeze.json" or WANTED.fullmatch(member)
            path = root / member
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(member))
        assert qc.load(root / "freeze.json") == frozen
        return checked_rows(frozen, root, record["trials"])


def main():
    from demo.reference_follow.reader import Library

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["freeze", "run", "publish", "replay"])
    cli.add_argument("--work", type=Path, default=WORK)
    cli.add_argument("--record", type=Path, default=RECORD)
    cli.add_argument("--archive", type=Path, help="Include or verify the portable raw model event and receipt archive")
    cli.add_argument("--expect-freeze")
    cli.add_argument("--partial", action="store_true", help="Publish the attempted prefix after a quota stop")
    opts = cli.parse_args()
    if opts.stage == "replay":
        rows = replay(qc.load(opts.record), opts.archive)
    else:
        seal = freeze(opts.work)
        signature = prior.digest_obj(seal)
        print("seal", signature, flush=True)
        if opts.stage == "freeze":
            return
        if opts.stage == "run":
            if opts.expect_freeze != signature:
                cli.error("Timed trial must use the frozen inputs and schedule")
            qc.check_login()
            prior.meter(opts.work)
            (opts.work / "neutral").mkdir(exist_ok=True)
            with closing(Library(FIXTURE / "corpus")) as lib:
                for job in seal["schedule"]:
                    run_one(opts.work, lib, seal, job)
            return
        rows = checked_rows(seal, opts.work, partial=opts.partial)
        record = {"freezeSHA256": signature, "freeze": seal, "trials": rows}
        if len(rows) < len(seal["schedule"]):
            record["unrunSlots"] = seal["schedule"][len(rows) :]
        qc.save(opts.record, record)
        if opts.archive:
            write_archive(opts.work, opts.archive)
            replay(qc.load(opts.record), opts.archive)
    print("verified", len(rows), "trials", sum(len(r["decisions"]) for r in rows), "model decisions", flush=True)


if __name__ == "__main__":
    main()
