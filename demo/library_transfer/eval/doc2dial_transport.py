"""Replay only incomplete included-only provider attempts, preserving timing and every original event hash."""

import argparse
import gzip
import json
import os
import time

from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import study


def check_attempts(folder, record, expected, allow_finished):
    assert record["inputSHA256"] == expected["inputSHA256"] and record["schemaSHA256"] == expected["schemaSHA256"]
    assert record["model"] == expected["model"] and record["reasoning"] == expected["reasoning"] == "medium"
    assert study.qc.digest((folder / "input.txt").read_bytes()) == record["inputSHA256"]
    assert study.native.live.digest_obj(study.read(folder / "schema.json")) == record["schemaSHA256"]
    complete = 0
    assembled = []
    for at in record["attempts"]:
        data = (folder / f"events-{at['n']}.jsonl").read_bytes()
        assert study.qc.digest(data) == at["eventsSHA256"]
        ev = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
        study.qc.verify_events(ev)
        turns = [e for e in ev if e["type"] == "turn.completed"]
        assert len(turns) == at["completedTurns"]
        complete += len(turns)
        if turns:
            assert allow_finished and at == record["attempts"][-1] and turns[0]["usage"] == record["usage"]
        assembled.append((at, data))
    assert complete == int(bool(record["decision"]))
    return assembled


def recover_one(primary, out, work):
    path = primary.relative_to(work / "sessions")
    public = out / "sessions" / path
    if (public / "receipt.json").exists():
        return
    initial = study.read(primary / "receipt.json")
    assert initial.get("failure") == "transport_exhausted" and not initial["decision"]
    prompt = (primary / "input.txt").read_text()
    schema = study.read(primary / "schema.json")
    inputs = [(primary, initial)]
    check_attempts(primary, initial, initial, False)
    retries = work / "transport-recovery" / path
    retries.mkdir(parents=True, exist_ok=True)
    for dest in sorted(retries.glob("retry-*")):
        if not (dest / "receipt.json").is_file():
            completed = sum(
                e["type"] == "turn.completed" for f in dest.glob("events-*.jsonl") for e in study.native.live.events(f)
            )
            raise RuntimeError(f"Inspect unfinished recovery attempt {dest} with {completed} completed turns")
        receipt = study.read(dest / "receipt.json")
        check_attempts(dest, receipt, initial, bool(receipt["decision"]))
        inputs.append((dest, receipt))
    assert sum(bool(r["decision"]) for _, r in inputs) <= 1
    if not inputs[-1][1]["decision"]:
        dest = retries / f"retry-{len(inputs):03d}"
        got, _ = study.native.live.call_model(work, dest, prompt, schema, model=initial["model"])
        check_attempts(dest, got, initial, bool(got["decision"]))
        inputs.append((dest, got))
        if not got["decision"]:
            return False
    complete = inputs[-1][1]
    assert complete["decision"] and not any(r["decision"] for _, r in inputs[:-1])
    temp = public.with_name(public.name + f"-assembled-{os.getpid()}")
    temp.mkdir(parents=True, exist_ok=False)
    attempts = []
    ledger = []
    for folder, r in inputs:
        offset = len(attempts)
        for item, data in check_attempts(folder, r, initial, folder == inputs[-1][0]):
            n = len(attempts) + 1
            attempts.append({**item, "n": n})
            (temp / f"events-{n}.jsonl.gz").write_bytes(gzip.compress(data, mtime=0))
        ledger.append(
            dict(
                source=str(folder.relative_to(work)),
                receiptSHA256=study.filehash(folder / "receipt.json"),
                firstMergedAttempt=offset + 1,
                attempts=len(r["attempts"]),
                completedTurns=int(bool(r["decision"])),
            )
        )
    study.qc.save(temp / "receipt.json", {**complete, "attempts": attempts})
    # Publish atomically. The original failed private folder and all new provider sessions remain intact.
    temp.rename(public)
    audit = out / "transport-recovery" / path
    audit.mkdir(parents=True, exist_ok=True)
    study.write_once(
        audit / "ledger.json",
        dict(
            model=initial["model"],
            promptSHA256=initial["inputSHA256"],
            sources=ledger,
            mergedReceiptSHA256=study.filehash(public / "receipt.json"),
            totalPhysicalAttempts=len(attempts),
            preservedElapsedMs=sum(r["elapsedMs"] for r in attempts),
        ),
    )
    study.native.session(str(path), prompt, schema, initial["model"], False)
    print("Recovered", path, "with", len(attempts), "metered attempts and one completed turn", flush=True)
    return True


def run(which, workers):
    out = trial.STAGES[which]
    stage = out.name
    while True:
        if (out / "quota-guard.json").is_file():
            return
        with study.context(out, stage):
            work = study.native.WORK
            study.verify_seal(out)
            pending = []
            for f in (work / "sessions").rglob("receipt.json"):
                if (out / "sessions" / f.relative_to(work / "sessions")).exists():
                    continue
                r = study.read(f)
                if not r["decision"]:
                    pending.append(f.parent)
            for dest in sorted(pending):
                if recover_one(dest, out, work) is False:
                    print("Provider still throttled; pause 60 seconds before the same guarded recovery.", flush=True)
                    time.sleep(60)
                    break
            else:
                try:
                    trial.run(which, workers)
                    return
                except RuntimeError as exc:
                    if "Answering transport exhausted:" not in str(exc):
                        raise
                    print("Transport timeout; original attempts saved. Retrying after 60 seconds.", flush=True)
                    time.sleep(60)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cohort", choices=trial.STAGES)
    p.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    args = p.parse_args()
    run(args.cohort, args.workers)
