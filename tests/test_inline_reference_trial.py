"""Control the paired arms, partial-run retention, and independent audit of added evidence."""

import copy
from collections import Counter
from contextlib import closing

import pytest

from demo.inline_reference import run_trial as trial
from demo.inline_reference import transfer_trial
from demo.inline_reference.reader import Library, tools_for
from demo.reference_follow import compat


def test_schedule_balances_which_agent_starts_and_reverses_each_pair():
    slots = trial.schedule([{"id": f"T{i:02}"} for i in range(16)])
    first = [(s["id"], s["arm"]) for s in slots if s["repeat"] == 1]
    second = [(s["id"], s["arm"]) for s in slots if s["repeat"] == 2]
    assert len(slots) == 64 and first == list(reversed(second))
    assert Counter(a for _, a in first[::2]) == {"follow": 8, "inline": 8}


def test_two_step_driver_uses_the_same_model_contract_and_separate_files():
    other = transfer_trial.configured_runner()
    assert other.FIXTURE.name == "transfer" and trial.FIXTURE.name == "fixture"
    assert all(getattr(other, field) != getattr(trial, field) for field in ("FIXTURE", "WORK", "RECORD", "ARCHIVE"))
    assert other.recorded.call_model is trial.recorded.call_model and other.ACTION == trial.ACTION


def test_prior_reader_verifies_source_and_drops_no_ranked_hits(tmp_path):
    (tmp_path / "policy.md").write_text("# Handbook\n\nAt lighthouse parcels, use J8 in the Joinery Directory.\n")
    (tmp_path / "join.md").write_text("# Joinery Directory\n\n## J8\n\nPut a burl tag in the parcel.\n")
    (tmp_path / "stamps.md").write_text("# Label Directory\n\n## J8\n\nStamp two green petals.\n")
    with closing(Library(tmp_path)) as lib, closing(compat.Library(tmp_path)) as old:
        query = {"query": "lighthouse"}
        correct = lib.session("inline").call("search", query)
        trial.audit_search(old, query, correct, "inline")
        assert "burl tag" in correct["view"] and "green petals" not in correct["view"]
        forged = copy.deepcopy(correct)
        wrong = old.documents["stamps.md"]
        forged["evidence"].append(wrong.trace(5, 5))
        forged["view"] += "\n" + wrong.excerpt(5, 5)
        with pytest.raises(AssertionError):
            trial.audit_search(old, query, forged, "inline")
        original = old.session("follow").call("search", query)
        trial.audit_search(old, query, original, "follow")
        with pytest.raises(AssertionError):
            trial.audit_search(old, query, correct, "follow")
        empty = copy.deepcopy(correct)
        empty["hits"] = []
        with pytest.raises(AssertionError):
            trial.audit_search(old, query, empty, "inline")
        assert tools_for("follow") == tools_for("inline")
