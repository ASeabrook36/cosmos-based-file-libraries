"""Freeze and time a local paired trial of inline entries versus the same reader with manual reference following."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from demo.reference_follow import compat, reader
from demo.reference_follow import run_trial as recorded
from demo.structure_visibility import run_trial as common

qc = common.qc
ARMS = ("follow", "inline")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture"
WORK = Path("/private/tmp/fli-inline-reference-20261204")
RECORD = ROOT / "records/local-inline-reference-trials-20261204.json"
ARCHIVE = ROOT / "output/inline-reference-replay.zip"
ACTION = recorded.ACTION["follow"]
WANTED = re.compile(recorded.WANTED.pattern.replace("(?:current|follow)", "(?:follow|inline)"))


def schedule(questions):
    return [{**job, "arm": {"flat": "follow", "structure": "inline"}[job["arm"]]} for job in common.schedule(questions)]


def lines(evidence):
    return {
        (span["document"], span["source_sha256"], n)
        for span in evidence
        for n in range(span["start_line"], span["end_line"] + 1)
    }


def audit_search(old, args, packet, arm):
    """Allow only original base hits and source lines obtainable with unqualified, scoped manual follows."""
    probe = old.session("follow")
    original = recorded.perform(probe, "search", args)
    if arm == "follow" or original.get("error"):
        assert original == packet
        return
    assert packet["hits"] == original["hits"]
    assert packet["evidence"][: len(original["evidence"])] == original["evidence"]
    # Breadcrumbs, rank headers and verbatim original excerpts must still appear in order.
    baseline_lines = original["view"].splitlines()
    rendered_lines = iter(packet["view"].splitlines())
    assert all(any(actual == expected for actual in rendered_lines) for expected in baseline_lines)
    base = lines(original["evidence"])
    delivered = lines(packet["evidence"])
    assert base <= delivered
    allowed = set(base)
    for hit in original["hits"]:
        ref = recorded.perform(probe, "follow_reference", {"id": hit["passage_id"]})
        cost = source_cost(old, ref["evidence"])
        if cost <= 140 and "Continue with read id=" not in ref["view"]:
            allowed.update(lines(ref["evidence"]))
    assert delivered <= allowed
    assert source_cost(old, packet["evidence"][len(original["evidence"]) :]) <= 240
    for span in packet["evidence"]:
        node = old.documents[span["document"]]
        start, end = span["start_line"], span["end_line"]
        assert span["source_sha256"] == node.doc.sha256 and 1 <= start <= end <= node.end
        assert node.doc.read(start, end).rstrip("\r\n") in packet["view"]


def source_cost(old, spans):
    return sum(old._size(old.documents[s["document"]].doc.read(s["start_line"], s["end_line"])) for s in spans)


def freeze(work=None):
    from demo.inline_reference.reader import Library, tools_for

    questions = qc.load(FIXTURE / "evaluation/questions.json")
    ids = [q["id"] for q in questions]
    assert len(ids) == 16 and ids == [q["id"] for q in qc.load(FIXTURE / "evaluation/gold.json")]
    assert (FIXTURE / "evaluation/routes.json").is_file()
    files = [
        Path(__file__),
        HERE / "protocol.md",
        HERE / "__main__.py",
        HERE / "reader.py",
        HERE / "evaluate.py",
        Path(recorded.__file__),
        Path(compat.__file__),
        Path(reader.__file__),
        Path(common.__file__),
        Path(qc.__file__),
        ROOT / "demo/reference_follow/server.py",
        ROOT / "demo/reference_follow/evaluate.py",
        ROOT / "demo/structure_visibility/reader.py",
        ROOT / "demo/structure_visibility/score_trial.py",
        ROOT / "demo/structure_visibility/review_answers.py",
        ROOT / "src/fli_demo/section_mcp.py",
        ROOT / "src/fli_demo/section_links_mcp.py",
        ROOT / "src/fli_demo/file_library_mcp.py",
        ROOT / "src/fli_demo/section_discovery.py",
        ROOT / "src/fli/chunking.py",
        ROOT / "src/fli/structure_lab.py",
        *sorted(FIXTURE.rglob("*.md")),
        *sorted((FIXTURE / "evaluation").glob("*.json")),
    ]
    schemas = {a: tools_for(a) for a in ARMS}
    assert schemas["follow"] == schemas["inline"] == reader.tools_for("follow")
    openings = {arm: {} for arm in ARMS}
    with closing(Library(FIXTURE / "corpus")) as library, closing(compat.Library(FIXTURE / "corpus")) as old:
        for q in questions:
            args = {"query": q["question"]}
            for arm in ARMS:
                packet = library.session(arm).call("search", args)
                audit_search(old, args, packet, arm)
                openings[arm][q["id"]] = packet
    frozen = {
        "files": {str(p.relative_to(ROOT)): qc.digest(p.read_bytes()) for p in files},
        "protocol": {
            "instructions": recorded.COMMON,
            "model": recorded.MODEL,
            "reasoning": "medium",
            "decisionSchemas": {arm: ACTION for arm in ARMS},
            "finalSchema": recorded.FINAL,
            "maxFollowups": recorded.FOLLOWUPS,
            "seed": common.SEED,
            "quotaGuardUsedPercent": common.USAGE_CEILING,
            "pythonVersion": sys.version.split()[0],
            "tiktokenVersion": version("tiktoken"),
            "disabledCliFeatures": recorded.DISABLED,
            "cliOptions": recorded.OPTIONS,
        },
        "questions": questions,
        "schedule": schedule(questions),
        "tools": schemas,
        "openings": openings,
    }
    frozen = json.loads(qc.encode(frozen))
    if work is not None:
        path = work / "freeze.json"
        if path.is_file():
            assert frozen == qc.load(path), "Inputs changed since freeze"
        else:
            qc.save(path, frozen)
    return frozen


def model_input(seal, row, history):
    initial = row["observations"][0]["packet"]["view"]
    prompt = recorded.prompt_for(row["question"], seal["tools"][row["arm"]], initial, history)
    schema = recorded.FINAL if len(history) == recorded.FOLLOWUPS else ACTION
    return prompt, schema


def timestep(history, index, obs):
    if index:
        history.append(
            {"action": {"name": obs["name"], "arguments": obs["arguments"]}, "result": obs["packet"]["view"]}
        )


def run_one(work, library, seal, job):
    folder = work / "trials" / common.key(job)
    checkpoint = folder / "checkpoint.json"
    if (folder / "trace.json").is_file():
        return
    if checkpoint.is_file():
        recorded.retain_checkpoint(folder)
        return
    arm, qid = job["arm"], job["id"]
    question = next(q["question"] for q in seal["questions"] if q["id"] == qid)
    row = {
        **job,
        "question": question,
        "model": recorded.MODEL,
        "observations": [],
        "decisions": [],
        "answer": "",
        "status": "in_progress",
        "attemptCount": 0,
        "totalUsage": {},
    }
    session = library.session(arm)
    usage, history = Counter(), []
    start, excluded = common.seconds_ns(), 0
    name, args = "search", {"query": question}
    while True:
        before = common.seconds_ns()
        result = recorded.perform(session, name, args)
        delivered = common.timepoint(start, excluded)
        index = len(row["decisions"])
        obs = {
            "name": name,
            "arguments": args,
            "packet": result,
            "visibleTokens": common.visible_tokens(result),
            "usageToIssue": dict(usage),
            "modelCallIndex": index,
            "localReadMs": delivered["wallElapsedMs"] - common.millis(before - start),
            **delivered,
        }
        row["observations"].append(obs)
        row.update(totalElapsedMs=obs["elapsedMs"], wallElapsedMs=obs["wallElapsedMs"])
        qc.save(checkpoint, row)
        if index == 0:
            assert result == seal["openings"][arm][qid]
        timestep(history, index, obs)
        prompt, schema = model_input(seal, row, history)
        receipt, delta = recorded.call_model(work, folder / "decisions" / f"{index + 1:02d}", prompt, schema)
        excluded += delta
        usage.update(receipt["usage"])
        point = common.timepoint(start, excluded)
        row["decisions"].append({**receipt, **point})
        row.update(
            totalUsage=dict(usage),
            attemptCount=row["attemptCount"] + len(receipt["attempts"]),
            totalElapsedMs=point["elapsedMs"],
            wallElapsedMs=point["wallElapsedMs"],
        )
        if receipt.get("failure"):
            row["status"] = receipt["failure"]
            break
        name, args = recorded.action_for(receipt["decision"])
        if name == "answer":
            row.update(status="completed", answer=args["answer"])
            break
        qc.save(checkpoint, row)
    qc.save(folder / "trace.json", row)
    print("retained", common.key(job), row["status"], flush=True)


def verify_row(library, old, seal, job, row, work=None):
    assert all(row[k] == v for k, v in job.items())
    arm, qid = job["arm"], job["id"]
    question = next(q["question"] for q in seal["questions"] if q["id"] == qid)
    assert row["question"] == question and row["model"] == recorded.MODEL
    session, reference = library.session(arm), old.session("follow")
    history, usage, previous = [], Counter(), 0
    name, args = "search", {"query": question}
    obs_list, decisions = row["observations"], row["decisions"]
    assert 1 <= len(obs_list) <= recorded.FOLLOWUPS + 1
    assert len(obs_list) - len(decisions) in ((0, 1) if row["status"] == "interrupted" else (0,))
    for index, obs in enumerate(obs_list):
        assert (name, args) == (obs["name"], obs["arguments"])
        result = recorded.perform(session, name, args)
        baseline = recorded.perform(reference, name, args)
        assert result == obs["packet"] and obs["visibleTokens"] == common.visible_tokens(result)
        if name == "search":
            audit_search(old, args, result, arm)
            assert result["hits"] == baseline["hits"]
            if arm == "inline":
                # Counterfactual follows below should have the same previously delivered original source lines.
                for ref in result["evidence"]:
                    reference.delivered[ref["document"]].update(range(ref["start_line"], ref["end_line"] + 1))
        else:
            assert result == baseline
        assert obs["usageToIssue"] == dict(usage) and obs["modelCallIndex"] == index
        assert obs["wallElapsedMs"] >= obs["elapsedMs"] >= previous
        previous = obs["elapsedMs"]
        if index == 0:
            assert result == seal["openings"][arm][qid]
        timestep(history, index, obs)
        if index == len(decisions):
            assert row["status"] == "interrupted"
            break
        decision = decisions[index]
        prompt, schema = model_input(seal, row, history)
        assert decision["wallElapsedMs"] >= decision["elapsedMs"] >= previous
        assert decision["model"] == recorded.MODEL and decision["reasoning"] == "medium"
        assert decision["inputSHA256"] == qc.digest(prompt.encode())
        assert decision["schemaSHA256"] == common.digest_obj(schema)
        assert decision["promptTokens"] == len(common.TOKENIZER.encode_ordinary(prompt))
        if work is not None:
            folder = work / "trials" / common.key(job) / "decisions" / f"{index + 1:02d}"
            recorded.verify_raw(folder, decision, prompt, schema)
        if decision.get("failure"):
            assert decision["decision"] is None and index == len(obs_list) - 1 and row["status"] == decision["failure"]
        else:
            name, args = recorded.action_for(decision["decision"])
            assert name == "answer" or name in [s["name"] for s in seal["tools"][arm]]
        usage.update(decision["usage"])
        previous = decision["elapsedMs"]
    if row["status"] == "completed":
        assert name == "answer" and args["answer"] == row["answer"]
    else:
        assert row["answer"] == ""
    assert row["totalElapsedMs"] == previous and row["totalUsage"] == dict(usage)
    assert row["attemptCount"] == sum(len(d["attempts"]) for d in decisions)


def checked_rows(seal, work=None, stored=None, partial=False):
    from demo.inline_reference.reader import Library

    rows = []
    with closing(Library(FIXTURE / "corpus")) as library, closing(compat.Library(FIXTURE / "corpus")) as old:
        jobs = seal["schedule"]
        if stored is not None:
            assert len(stored) <= len(jobs)
            jobs = jobs[: len(stored)]
        for i, job in enumerate(jobs):
            folder = work / "trials" / common.key(job) if work is not None else None
            if partial and not (folder / "trace.json").is_file():
                if not (folder / "checkpoint.json").is_file():
                    assert all(not (work / "trials" / common.key(j)).exists() for j in jobs[i:])
                    break
                recorded.retain_checkpoint(folder)
            row = stored[i] if stored is not None else qc.load(folder / "trace.json")
            if folder is not None:
                assert row == qc.load(folder / "trace.json")
            verify_row(library, old, seal, job, row, work)
            rows.append(row)
    threads = [d["thread"] for row in rows for d in row["decisions"] if d["thread"]]
    assert len(threads) == len(set(threads))
    return rows


def archive_replay(path, work=None, record=None):
    if work is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            pending = Path(temp) / "replay.zip"
            with ZipFile(pending, "w", ZIP_DEFLATED) as z:
                for p in sorted(work.rglob("*")):
                    name = p.relative_to(work).as_posix()
                    if name == "freeze.json" or WANTED.fullmatch(name):
                        z.write(p, name)
            pending.chmod(0o600)
            pending.replace(path)
    with tempfile.TemporaryDirectory() as temp, ZipFile(path) as z:
        scratch = Path(temp)
        assert len(set(z.namelist())) == len(z.namelist()) and z.testzip() is None
        for name in z.namelist():
            assert name == "freeze.json" or WANTED.fullmatch(name)
            dest = scratch / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(name))
        assert qc.load(scratch / "freeze.json") == record["freeze"]
        checked_rows(record["freeze"], scratch, record["trials"])


def main():
    from demo.inline_reference.reader import Library

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("freeze", "run", "publish", "replay"))
    cli.add_argument("--work", type=Path, default=WORK)
    cli.add_argument("--record", type=Path, default=RECORD)
    cli.add_argument("--archive", type=Path, help="Write or independently restore/verify the portable raw receipts")
    cli.add_argument("--expect-freeze")
    cli.add_argument("--partial", action="store_true", help="Publish attempted prefix only after quota stop")
    args = cli.parse_args()
    if args.stage == "replay":
        rec = qc.load(args.record)
        seal = freeze()
        for field in ("pythonVersion", "tiktokenVersion"):
            seal["protocol"][field] = rec["freeze"]["protocol"][field]
        assert seal == rec["freeze"] and common.digest_obj(seal) == rec["freezeSHA256"]
        assert rec.get("unrunSlots", []) == seal["schedule"][len(rec["trials"]) :]
        if args.archive:
            archive_replay(args.archive, record=rec)
        else:
            checked_rows(seal, stored=rec["trials"])
        print("verified", len(rec["trials"]), "original trials", flush=True)
        return
    seal = freeze(args.work)
    signature = common.digest_obj(seal)
    print("seal", signature, flush=True)
    if args.stage == "run":
        if args.expect_freeze != signature:
            cli.error("A live run requires the frozen input digest")
        qc.check_login()
        common.meter(args.work)
        (args.work / "neutral").mkdir(exist_ok=True)
        with closing(Library(FIXTURE / "corpus")) as library:
            for job in seal["schedule"]:
                run_one(args.work, library, seal, job)
    elif args.stage == "publish":
        rows = checked_rows(seal, args.work, partial=args.partial)
        rec = {"freezeSHA256": signature, "freeze": seal, "trials": rows}
        if len(rows) < len(seal["schedule"]):
            rec["unrunSlots"] = seal["schedule"][len(rows) :]
        qc.save(args.record, rec)
        if args.archive:
            archive_replay(args.archive, work=args.work, record=rec)
        print("verified", len(rows), "trials", sum(len(r["decisions"]) for r in rows), "model decisions")


if __name__ == "__main__":
    main()
