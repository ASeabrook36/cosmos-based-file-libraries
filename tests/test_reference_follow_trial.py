"""The paired runner retains rejected physical turns and reconstructs the experimental receipts."""

import json
from collections import Counter

import pytest

from demo.reference_follow import run_trial as trial


def test_reference_trials_are_counterbalanced():
    jobs = trial.schedule([{"id": f"T{i:02}"} for i in range(14)])
    assert len(jobs) == 56
    repeats = [[(j["id"], j["arm"]) for j in jobs if j["repeat"] == repeat] for repeat in (1, 2)]
    assert repeats[1] == list(reversed(repeats[0]))
    for observations in repeats:
        assert Counter(arm for _, arm in observations[::2]) == {"current": 7, "follow": 7}


@pytest.mark.parametrize("forbidden", [True, False])
def test_completed_turn_never_replaced_and_measured(tmp_path, monkeypatch, forbidden):
    usage = {"input_tokens": 8, "cached_input_tokens": 2, "output_tokens": 3}
    decision = {"answer": "ok"}
    checks = []
    monkeypatch.setattr(trial.prior, "meter", lambda work: checks.append(work))

    def launch(command, *, input, stdout, **kwargs):
        assert 'forced_login_method="chatgpt"' in command
        assert not any(k.startswith(("AZURE", "OPENAI_")) or k.endswith("_API_KEY") for k in kwargs["env"])
        events = [{"type": "thread.started", "thread_id": "unit"}]
        if forbidden:
            events.append({"type": "item.completed", "item": {"type": "mcp_tool_call"}})
        events.extend(
            [
                {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(decision)}},
                {"type": "turn.completed", "usage": usage},
            ]
        )
        for e in events:
            print(json.dumps(e), file=stdout)
        (tmp_path / "call" / "reply-1.json").write_text(json.dumps(decision))
        return type("Result", (), {"returncode": 0})()

    monkeypatch.setattr(trial.subprocess, "run", launch)
    receipt, excluded = trial.call_model(tmp_path, tmp_path / "call", "one test", trial.FINAL)
    assert checks == [tmp_path] and excluded >= 0
    assert receipt["usage"] == usage and len(receipt["attempts"]) == 1
    assert receipt["decision"] == (None if forbidden else decision)
    assert receipt.get("failure") == ("rejected_runtime_action" if forbidden else None)
    trial.verify_raw(tmp_path / "call", receipt, "one test", trial.FINAL)
