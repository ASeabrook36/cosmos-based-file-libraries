"""Retain a guard-rejected empty resource-list probe and close its interrupted trial at the last valid checkpoint."""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime

import run_long_trial as transfer
from reader import Library
from run_trial import digest_obj, key, qc, read_json, verify_row

INCIDENTS = transfer.RECORD.with_name("local-structure-visibility-long-interruptions-20261204.json")


def file_times(path):
    s = path.stat()
    return {
        "createdUTC": datetime.fromtimestamp(s.st_birthtime, UTC).isoformat(),
        "modifiedUTC": datetime.fromtimestamp(s.st_mtime, UTC).isoformat(),
        "sha256": qc.digest(path.read_bytes()),
    }


def retain(job_id):
    work = transfer.WORK
    seal = transfer.transfer_inputs(work)
    job = next(j for j in seal["schedule"] if key(j) == job_id)
    path = work / "trials" / job_id
    checkpoint = path / "checkpoint.json"
    row = read_json(checkpoint)
    assert row["status"] == "in_progress" and len(row["observations"]) == len(row["decisions"]) + 1
    decision = len(row["observations"])
    folder = path / "decisions" / f"{decision:02d}"
    events_file = folder / "events-1.jsonl"
    assert list(folder.glob("events-*.jsonl")) == [events_file]
    events = [json.loads(s) for s in events_file.read_text().splitlines()]
    finished = [e for e in events if e["type"] == "turn.completed"]
    assert len(finished) == 1
    calls = [e["item"] for e in events if e["type"] == "item.completed" and e["item"]["type"] == "mcp_tool_call"]
    assert calls and all(
        c["server"] == "codex"
        and c["tool"] == "list_mcp_resources"
        and c["arguments"] == {}
        and c["status"] == "completed"
        and c["error"] is None
        and len(c["result"]["content"]) == 1
        and json.loads(c["result"]["content"][0]["text"]) == {"resources": []}
        for c in calls
    )
    assert {e["item"]["type"] for e in events if "item" in e} <= {"agent_message", "mcp_tool_call", "reasoning"}
    assert not (folder / "receipt.json").exists() and not (folder / "attempt-1.json").exists()
    reply = folder / "reply-1.json"
    incident = {
        **job,
        "decisionNumber": decision,
        "freezeSHA256": digest_obj(seal),
        "checkpoint": file_times(checkpoint),
        "files": {p.name: file_times(p) for p in sorted(folder.iterdir())},
        "calls": [{k: c[k] for k in ("server", "tool", "arguments", "status", "result")} for c in calls],
        "usage": finished[0]["usage"],
        "approxProcessWindowMs": round((reply.stat().st_mtime - events_file.stat().st_birthtime) * 1000, 3),
        "timeMethod": (
            "File creation for the event log to the last write of the reply; approximate, not a monotonic timer. "
            "Quota checks precede the event log."
        ),
        "disposition": (
            "Retain all original evidence delivered before the rejected model turn. No answer or new tool "
            "request from that turn counted. No replacement. "
            "The additional physical model usage is reported separately."
        ),
    }
    target = path / "trace.json"
    row["status"] = "interrupted"
    with closing(Library(transfer.FIXTURE / "corpus")) as lib:
        verify_row(lib, seal, row, work)
    ledger = read_json(INCIDENTS) if INCIDENTS.exists() else {}
    if job_id in ledger:
        assert ledger[job_id] == incident
    else:
        ledger[job_id] = incident
        qc.save(INCIDENTS, ledger)
    if target.exists():
        assert read_json(target) == row
    else:
        qc.save(target, row)
    print(
        job_id,
        "retained",
        len(row["decisions"]),
        "valid decisions and",
        len(row["observations"]),
        "original tool responses",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job")
    retain(parser.parse_args().job)
