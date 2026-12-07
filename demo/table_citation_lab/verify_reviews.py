"""Archive or replay the local subscription event receipts for each blind review."""

import argparse
import json
from zipfile import ZIP_DEFLATED, ZipFile

import trial

from demo.frozen_transfer import grade as common

JOBS = {
    "primary": (trial.OUT, trial.WORK / "review-primary"),
    "recovery": (trial.OUT / "recovery", trial.WORK / "review-recovery"),
    **{s: (trial.OUT / "line-open" / s, trial.WORK / ("line-open-" + s)) for s in ("prior", "fresh", "native")},
    "auto": (trial.OUT / "autolink", trial.WORK / "line-transfer/review-active"),
    "transfer": (trial.OUT / "line-transfer", trial.WORK / "line-transfer/review-passive"),
}


def validate(series, publish=False):
    out, work = JOBS[series]
    stored = out / "review-events.zip"
    destination = stored.with_suffix(".partial") if publish else stored
    reviews = trial.read(out / "reviews.json")
    seen = set()
    with ZipFile(destination, "w" if publish else "r", ZIP_DEFLATED) as z:
        for obj in reviews["reviews"]:
            rec = obj["receipt"]
            group = f"r{obj['role'] + 1}-{common.idhash(obj['ids'])[:12]}"

            def data(file, where=group):
                name = where + "/" + file
                if name in seen:
                    raise ValueError("Duplicate receipt path")
                seen.add(name)
                if publish:
                    b = (work / name).read_bytes()
                    z.writestr(name, b)
                    return b
                return z.read(name)

            assert trial.sha(data("input.txt")) == rec["inputSHA256"]
            completions = []
            for a in rec["attempts"]:
                events = data(f"events-{a['n']}.jsonl")
                assert trial.sha(events) == a["eventsSHA256"]
                decoded = [json.loads(v) for v in events.splitlines() if v.startswith(b"{")]
                trial.model.qc.verify_events(decoded)
                done = [e for e in decoded if e["type"] == "turn.completed"]
                assert len(done) == a["completedTurns"]
                if done:
                    assert done[0]["usage"] == rec["usage"]
                    assert next(e["thread_id"] for e in decoded if e["type"] == "thread.started") == rec["thread"]
                    messages = [
                        e["item"]["text"]
                        for e in decoded
                        if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                    ]
                    assert json.loads(messages[-1]) == rec["decision"]
                    completions.extend(done)
            assert len(completions) == 1
        assert set(z.namelist()) == seen
    if publish:
        destination.replace(stored)
    print(series, len(reviews["reviews"]), "review sessions", len(seen), "verified files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("series", nargs="+", choices=JOBS)
    args = parser.parse_args()
    for group in args.series:
        validate(group, args.publish)
