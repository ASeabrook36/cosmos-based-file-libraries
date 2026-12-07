"""Protect the hard study's pairing and included-quota stop condition."""

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def study(monkeypatch):
    folder = Path(__file__).resolve().parents[1] / "demo/section_discovery/evaluation"
    monkeypatch.syspath_prepend(str(folder))
    return importlib.import_module("run_hard")


def test_plan_and_pairing_preserve_questions_and_repeats(study):
    arms = ("passages", "headings")
    jobs = study.make_plan(["a", "b", "c"], arms)
    assert jobs == study.make_plan(["c", "a", "b"], arms)
    assert len(set(jobs)) == len(jobs) == 12
    scores = {("a", "passages"): 2, ("b", "headings"): 1}
    rows = [{"id": q, "arm": a, "pass": r <= scores.get((q, a), 0)} for q, a, r in jobs]
    result = study.comparison(rows, arms, ("a", "b", "c"))["passages_versus_headings"]
    assert result["greaterRepeatPassCount"] == {"passages": 1, "headings": 1, "tie": 1}
    assert result["questions"] == {"a": [2, 0], "b": [0, 1], "c": [0, 0]}


@pytest.mark.parametrize("window", [{"usedPercent": 80}, None])
def test_unknown_or_full_allowance_stops_all_new_calls(study, tmp_path, monkeypatch, window):
    import threading

    guard = SimpleNamespace(work=tmp_path, quota_lock=threading.Lock(), paused=False, usage_checks=0, next_check=0)
    monkeypatch.setattr(study, "rate_limits", lambda: {"primary": window})
    with pytest.raises(RuntimeError, match="Pause before"):
        study.GuardedPilot.guard(guard)
    assert guard.paused
    monkeypatch.setattr(study, "rate_limits", lambda: pytest.fail("Should have stopped"))
    with pytest.raises(RuntimeError, match="stopped"):
        study.GuardedPilot.guard(guard)


def test_optional_one_read_condition_prohibits_a_second_tool(study, tmp_path, monkeypatch):
    import json

    run = study.GuardedPilot.__new__(study.GuardedPilot)
    run.followups, run.work, run.guard = 1, tmp_path, lambda: None
    calls = []

    def reply(_, p, schema, _folder):
        calls.append((p, schema))
        return {}, {}

    monkeypatch.setattr(study.Pilot, "model", reply)
    prompt = study.ANSWER + "\n" + study.encode({"question": "q", "observations": [], "tools": ["read_source"]})
    for turn in range(2):
        run.model(prompt, study.answer_schema(["read_source"]), tmp_path / "decisions" / "Q-arm-1" / str(turn))
    assert [json.loads(p.rsplit("\n", 1)[1])["remainingFollowupCalls"] for p, _ in calls] == [1, 0]
    assert [set(schema["properties"]["action"]["enum"]) for _, schema in calls] == [
        {"answer", "read_source"},
        {"answer"},
    ]


def test_transfer_rejects_unbalanced_evidence_slots(study, tmp_path):
    transfer = importlib.import_module("run_hard_transfer")
    run = SimpleNamespace(work=tmp_path)
    jobs = [("Q", a, 1) for a in transfer.ARMS]
    for i, job in enumerate(jobs):
        opening = {"result": {"sources": ["passage"]}}
        section = {"result": {"sections": ["section"], "sources": [str(i), "extra"]}}
        study.save(tmp_path / "answers" / f"{study.slug(job)}.json", {"observations": [opening, section]})
    transfer.verify_openings(run, jobs)
    last = tmp_path / "answers" / f"{study.slug(jobs[-1])}.json"
    item = study.load(last)
    item["observations"][1]["result"]["sources"].pop()
    study.save(last, item)
    with pytest.raises(ValueError, match="matched"):
        transfer.verify_openings(run, jobs)


def test_passage_only_server_denies_section_operations(study, tmp_path):
    only = importlib.import_module("run_passage_only")
    (tmp_path / "source.md").write_text("# Guidance\n\n## Signals\n\nA round signal is blue.\n")
    server = only.server(tmp_path)
    server.ready = True
    assert [tool["name"] for tool in server.tool_list()] == ["search_passages"]
    assert server.call("search_passages", {"query": "signals"})["sources"]
    for name in ("read_source", "find_sections"):
        packet = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": name, "arguments": {}}}
        assert server.handle(packet)["error"]["message"] == "Unknown tool"
