"""Regression checks for the local discovery pilot's quota receipts and source/grade bindings."""

import importlib
from pathlib import Path

import pytest


@pytest.fixture
def harness(monkeypatch):
    folder = Path(__file__).resolve().parents[1] / "demo/section_discovery/evaluation"
    monkeypatch.syspath_prepend(str(folder))
    return importlib.import_module("run_pilot")


def test_transport_advisory_does_not_authorize_model_tools(harness):
    verify = importlib.import_module("quota_cli").verify_events
    advisory = {"type": "error", "message": "Falling back from WebSockets to HTTPS transport. Reconnecting."}
    verify([{"type": "item.completed", "item": advisory}])
    for bad in ({"type": "error", "message": "Other error"}, {"type": "command_execution"}):
        with pytest.raises(RuntimeError, match="Unexpected model event"):
            verify([{"type": "item.completed", "item": bad}])


def test_original_text_hash_and_lines_must_agree(harness, tmp_path):
    original = b"title\nfirst\nsecond\n"
    (tmp_path / "s.md").write_bytes(original)
    source = {
        "citation": "s.md:L2-L3",
        "document": "s.md",
        "start_line": 2,
        "end_line": 3,
        "source_sha256": harness.digest(original),
        "text": "first\nsecond\n",
    }
    harness.check_source_values([source], tmp_path)
    assert harness.delivered_span(("s.md", 3, 3), [source])
    assert not harness.delivered_span(("s.md", 3, 4), [source])
    for change in [{"text": "first\nchanged"}, {"citation": "s.md:L1-L3"}, {"source_sha256": "0" * 64}]:
        with pytest.raises(ValueError):
            harness.check_source_values([{**source, **change}], tmp_path)


def test_unanswerable_does_not_excuse_an_unbacked_positive_fact(harness, tmp_path):
    pilot = harness.Pilot.__new__(harness.Pilot)
    pilot.gold = {
        "Q": {
            "unanswerable": True,
            "claims": [
                {"id": "NEG", "fact": "No deadline is stated.", "abstention": True},
                {"id": "POS", "fact": "The system sends a reminder."},
            ],
        }
    }
    grade = {
        "materialExtra": False,
        "reason": "",
        "claims": [
            {"id": key, "correct": True, "supported": True, "citations": [], "reason": ""} for key in ("NEG", "POS")
        ],
    }
    pilot.model = lambda *args: (grade, {"usage": {}})
    item = {
        "id": "Q",
        "question": "When is the deadline?",
        "answer": "The deadline is unspecified. A reminder is sent.",
        "observations": [{"result": {"sources": []}}],
    }
    result = pilot.judge(("Q", "passages", 1), 1, item, tmp_path / "review")
    assert [c["supported"] for c in result["claims"]] == [True, False]
    assert not harness.whole_pass(result)
