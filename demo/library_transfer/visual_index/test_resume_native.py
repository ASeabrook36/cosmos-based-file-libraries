import json

import pytest

from demo.library_transfer.eval import study
from demo.library_transfer.visual_source import trial

from .resume_native import recover_completed_timeout


def timeout(tmp_path, monkeypatch, *, extra_item=False, conflicting_reply=False):
    model = study.native.MODELS["luna"]
    prompt = "Answer from this original source."
    label = "answer/luna/" + trial.sha([prompt, None, model])[:24]
    monkeypatch.setattr(study.native, "WORK", tmp_path / "private")
    folder = study.native.WORK / "sessions" / label
    folder.mkdir(parents=True)
    (folder / "input.txt").write_text(prompt)
    study.write_once(folder / "schema.json", trial.ANSWER)
    decision = {"answer": "a", "evidence": "[p1] a"}
    events = [{"type": "thread.started", "thread_id": "original"}, {"type": "turn.started"}]
    if extra_item:
        events.append({"type": "item.completed", "item": {"type": "mcp_tool_call"}})
    events += [
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(decision)}},
        {"type": "turn.completed", "usage": {"input_tokens": 1100, "output_tokens": 19}},
    ]
    raw = "\n".join(json.dumps(e) for e in events).encode()
    (folder / "events-1.jsonl").write_bytes(raw)
    (folder / "reply-1.json").write_text('{"answer":"different"}' if conflicting_reply else "")
    study.write_once(
        folder / "attempt-1.json",
        dict(n=1, returnCode=124, elapsedMs=210100, completedTurns=1, eventsSHA256=study.qc.digest(raw)),
    )
    return (tmp_path / "stage", label, prompt, trial.ANSWER, model), folder, decision


def test_preserves_original_completion_and_full_timeout(tmp_path, monkeypatch):
    args, folder, original = timeout(tmp_path, monkeypatch)
    assert recover_completed_timeout(*args)
    receipt = study.read(folder / "receipt.json")
    assert receipt["decision"] == original and receipt["attempts"][0]["elapsedMs"] == 210100
    assert receipt["usage"]["input_tokens"] == 1100 and receipt["thread"] == "original"
    assert (folder / "reply-1.json").read_bytes() == b""
    assert not recover_completed_timeout(*args)


def test_rejects_conflicting_native_reply(tmp_path, monkeypatch):
    args, folder, _ = timeout(tmp_path, monkeypatch, conflicting_reply=True)
    assert not recover_completed_timeout(*args)
    assert not (folder / "receipt.json").exists()


def test_tool_turn_cannot_be_recovered_as_source_only(tmp_path, monkeypatch):
    args, folder, _ = timeout(tmp_path, monkeypatch, extra_item=True)
    with pytest.raises(RuntimeError, match="Unexpected model event"):
        recover_completed_timeout(*args)
    assert not (folder / "receipt.json").exists()
