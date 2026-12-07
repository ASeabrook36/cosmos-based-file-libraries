"""Verify the published model answers and token counts against the original Codex event streams."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.frozen_transfer import run_answers as primary  # noqa: E402

qc = primary.qc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=("luna", "sol"), required=True)
    parser.add_argument(
        "--publish", action="store_true", help="Package the events from the original temporary sessions"
    )
    args = parser.parse_args()
    records = primary.RECORDS if args.tier == "luna" else primary.RECORDS / "sol"
    run = "answers" if args.tier == "luna" else "sol"
    work = Path(f"/private/tmp/fli-frozen-transfer-{run}-20261206")
    answers = qc.load(records / "answers.json")
    plan = qc.load(records / "answer-plan.json")
    packets_path = primary.RECORDS / "packets.json"
    assert qc.digest(packets_path.read_bytes()) == plan["packetsSHA256"]
    packets = {(row["id"], row["arm"]): row for row in qc.load(packets_path)}
    assert len(answers) == len(plan["conditionOrder"]) == len(packets)
    archive = records / "answer-events.zip"
    if args.publish:
        with ZipFile(archive.with_suffix(".partial"), "w", ZIP_DEFLATED) as streams:
            for result in answers:
                for a in result["receipt"]["attempts"]:
                    name = f"{result['order']:03}/events-{a['n']}.jsonl"
                    data = (work / "sessions" / name).read_bytes()
                    assert qc.digest(data) == a["eventsSHA256"]
                    streams.writestr(name, data)
        archive.with_suffix(".partial").replace(archive)
    threads = set()
    with ZipFile(archive) as streams:
        for order, (condition, row) in enumerate(zip(plan["conditionOrder"], answers, strict=True), 1):
            stub = packets[condition["id"], condition["arm"]]
            assert row["id"] == stub["id"] and row["arm"] == stub["arm"] and row["question"] == stub["question"]
            assert qc.digest(stub["packet"].encode()) == row["packetSHA256"]
            assert qc.digest(primary.prompt(stub).encode()) == row["promptSHA256"] == row["receipt"]["inputSHA256"]
            assert row["model"] == plan["model"] and row["order"] == order
            assert abs(sum(a["elapsedMs"] for a in row["receipt"]["attempts"]) - row["elapsedMs"]) < 1e-6
            receipt = row["receipt"]
            assert receipt["thread"] not in threads
            threads.add(receipt["thread"])
            completed_events = []
            for attempt in receipt["attempts"]:
                data = streams.read(f"{order:03}/events-{attempt['n']}.jsonl")
                assert qc.digest(data) == attempt["eventsSHA256"]
                events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
                qc.verify_events(events)
                done = [event for event in events if event["type"] == "turn.completed"]
                assert len(done) == attempt["completedTurns"]
                if done:
                    completed_events.append(events)
            (events,) = completed_events
            (used,) = [e["usage"] for e in events if e["type"] == "turn.completed"]
            (thread,) = [e["thread_id"] for e in events if e["type"] == "thread.started"]
            messages = [
                e["item"]["text"]
                for e in events
                if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
            ]
            assert thread == receipt["thread"] and row["usage"] == receipt["usage"] == used
            assert row["status"] == "answered" and json.loads(messages[-1])["answer"] == row["answer"]
    report = {
        "model": plan["model"],
        "verifiedSessions": len(threads),
        "archiveSHA256": qc.digest(archive.read_bytes()),
        "answerRecordSHA256": qc.digest((records / "answers.json").read_bytes()),
        "planSHA256": qc.digest((records / "answer-plan.json").read_bytes()),
    }
    if args.publish:
        qc.save(records / "answer-audit.json", report)
    else:
        assert report == qc.load(records / "answer-audit.json")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
