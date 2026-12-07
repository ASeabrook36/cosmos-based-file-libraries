"""Resume a frozen visual trial after transport errors while preserving all measured attempts."""

import argparse
import gzip
import json
import time
from unittest.mock import patch

from jsonschema import validate

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import terminal
from demo.library_transfer.visual_source import native, trial

from . import native_answers


def check_inputs(label, folder, prompt, schema, model):
    assert (folder / "input.txt").read_text() == prompt
    assert study.read(folder / "schema.json") == schema
    attachment = native.ATTACHMENT.get()
    image = attachment[1] if attachment else None
    if label.startswith("answer/"):
        _, tier, key = label.split("/")
        assert study.native.MODELS[tier] == model
        assert key == trial.sha([prompt, image, model])[:24]
    if attachment:
        assert study.filehash(attachment[0]) == image
    return image


def recover_completed_timeout(stage, label, prompt, schema, model):
    """Use the original completed event when the CLI timed out before saving its reply."""
    folder = study.native.WORK / "sessions" / label
    receipt = folder / "receipt.json"
    if receipt.exists() or not label.startswith("answer/"):
        return False
    image = check_inputs(label, folder, prompt, schema, model)
    files = sorted(folder.glob("attempt-*.json"), key=lambda p: int(p.stem.split("-")[-1]))
    if not files or len(files) != len(list(folder.glob("events-*.jsonl"))):
        return False
    attempts = [study.read(path) for path in files]
    if [a["n"] for a in attempts] != list(range(1, len(files) + 1)):
        return False
    final = attempts[-1]
    if final["returnCode"] != 124 or final["completedTurns"] != 1:
        return False
    if any(a["completedTurns"] for a in attempts[:-1]):
        return False
    for attempt in attempts:
        data = (folder / f"events-{attempt['n']}.jsonl").read_bytes()
        assert study.qc.digest(data) == attempt["eventsSHA256"]
        events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
        study.qc.verify_events(events)
        done = [event for event in events if event["type"] == "turn.completed"]
        assert len(done) == attempt["completedTurns"]
    messages = [
        e["item"]["text"] for e in events if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
    ]
    threads = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    if len(messages) != 1 or len(threads) != 1 or events[-1] != done[0]:
        return False
    decision = json.loads(messages[0])
    validate(decision, schema)
    raw = (folder / f"reply-{final['n']}.json").read_bytes()
    if raw and json.loads(raw) != decision:
        return False
    rec = dict(
        thread=threads[0],
        model=model,
        reasoning="medium",
        attempts=attempts,
        inputSHA256=study.qc.digest(prompt.encode()),
        schemaSHA256=study.native.live.digest_obj(schema),
        outputSHA256=study.qc.digest(messages[0].encode()),
        decision=decision,
        usage=done[0]["usage"],
    )
    study.write_once(
        stage / "completed-timeout" / (label + ".json"),
        dict(
            originalEventsSHA256=final["eventsSHA256"],
            originalReplyFileSHA256=study.qc.digest(raw),
            source="Single final agent_message and turn.completed in the original timed-out Codex event stream.",
            imageSHA256=image,
            receipt=rec,
        ),
    )
    study.write_once(receipt, rec)
    print("Recovered original completed turn without a new call", label, flush=True)
    return True


def archive_transport(stage, label, prompt, schema, model):
    folder = study.native.WORK / "sessions" / label
    receipt = folder / "receipt.json"
    if (stage / "sessions" / label / "receipt.json").exists() or not receipt.is_file():
        return False
    rec = study.read(receipt)
    if rec["decision"] or rec["model"] != model or (folder / "input.txt").read_text() != prompt:
        return False
    image = check_inputs(label, folder, prompt, schema, model)
    events = {}
    for a in rec["attempts"]:
        data = (folder / f"events-{a['n']}.jsonl").read_bytes()
        assert study.qc.digest(data) == a["eventsSHA256"]
        decoded = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
        errors = [str(e).lower() for e in decoded if e["type"] in {"error", "turn.failed"}]
        if (
            a["completedTurns"]
            or any(e.get("usage") or e["type"] == "turn.completed" for e in decoded)
            or any(e["type"] not in {"thread.started", "turn.started", "error", "turn.failed"} for e in decoded)
            or not any("429" in msg for msg in errors)
            or any(
                s in msg
                for msg in errors
                for s in ("spend control", "usage limit", "quota exhausted", "insufficient_quota")
            )
        ):
            return False
        events[a["n"]] = data
    if not events:
        return False
    tag = study.filehash(receipt)
    archive = stage / "transport-archive" / label / tag
    private = study.native.WORK / "transport-archive" / label / tag
    archive.mkdir(parents=True, exist_ok=True)
    for n, data in events.items():
        path = archive / f"events-{n}.jsonl.gz"
        if not path.exists():
            path.write_bytes(gzip.compress(data, mtime=0))
        assert gzip.decompress(path.read_bytes()) == data
    study.write_once(archive / "receipt.json", rec)
    study.write_once(
        archive / "transport.json",
        dict(
            label=label,
            model=model,
            promptSHA256=study.qc.digest(prompt.encode()),
            schemaSHA256=study.native.live.digest_obj(schema),
            imageSHA256=image,
            elapsedMs=sum(a["elapsedMs"] for a in rec["attempts"]),
            attempts=len(events),
            completed=0,
            usageReported=False,
        ),
    )
    private.parent.mkdir(parents=True, exist_ok=True)
    assert not private.exists()
    folder.rename(private)
    print("Archived provider 429 attempts with zero completed turns", label, len(events), flush=True)
    return True


def run(universe, workers):
    original = terminal.read_or_run

    def invoke(stage, label, prompt, schema, model, live):
        for retry in range(3):
            try:
                return original(stage, label, prompt, schema, model, live)
            except RuntimeError as exc:
                if "Inspect completed unpublished session" in str(exc) and recover_completed_timeout(
                    stage, label, prompt, schema, model
                ):
                    return original(stage, label, prompt, schema, model, live)
                if (
                    retry == 2
                    or "Answering transport exhausted:" not in str(exc)
                    or not archive_transport(stage, label, prompt, schema, model)
                ):
                    raise
                time.sleep(10 * (retry + 1))
                study.native.preflight()

    with patch.object(terminal, "read_or_run", invoke):
        native_answers.run(universe, workers, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("universe", choices=native_answers.text_rank.UNIVERSES)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    run(args.universe, args.workers)
