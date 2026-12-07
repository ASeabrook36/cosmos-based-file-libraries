"""Archive the guarded review event records and replay each judgement against its signed-in session output."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from demo.frozen_transfer.grade import idhash
from demo.row_header_trial.run_answers import qc
from demo.table_citation_lab.native.prepare import RECORD, read, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sparse", action="store_true")
    group.add_argument("--groups", action="store_true")
    parser.add_argument(
        "--from-work", type=Path, help="Write the audit archive from the original review session directory"
    )
    args = parser.parse_args()
    target = RECORD / "sparse" if args.sparse else RECORD
    if args.groups:
        target = RECORD / "groups"
    trials = read(target / "reviews.json")["reviews"]
    archive = target / "review-events.zip"
    blobs = {}
    for trial in trials:
        folder = f"r{trial['role'] + 1}-{idhash(trial['ids'])[:12]}"
        for attempt in trial["receipt"]["attempts"]:
            filename = f"{folder}/events-{attempt['n']}.jsonl"
            assert filename not in blobs
            blobs[filename] = (attempt, trial["receipt"])
    if args.from_work and not archive.exists():
        partial = archive.with_suffix(".partial")
        with ZipFile(partial, "w", ZIP_DEFLATED) as out:
            for filename in blobs:
                out.write(args.from_work / filename, filename)
        partial.replace(archive)
    with ZipFile(archive) as files:
        assert set(files.namelist()) == set(blobs)
        for name, (attempt, receipt) in blobs.items():
            raw = files.read(name)
            assert sha(raw) == attempt["eventsSHA256"]
            events = [json.loads(line) for line in raw.splitlines() if line.startswith(b"{")]
            qc.verify_events(events)
            turns = [e for e in events if e["type"] == "turn.completed"]
            if turns:
                assert len(turns) == 1 and turns[0]["usage"] == receipt["usage"]
                assert [e["thread_id"] for e in events if e["type"] == "thread.started"] == [receipt["thread"]]
                messages = [
                    e["item"]["text"]
                    for e in events
                    if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                ]
                assert json.loads(messages[-1]) == receipt["decision"]
    print(len(trials), "blind review sessions verified from original Codex events")


if __name__ == "__main__":
    main()
