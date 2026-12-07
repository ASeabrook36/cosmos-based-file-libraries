import pytest

from demo.library_transfer.reader.test_reader import TestEncoder as Encoder

from .__main__ import inspect
from .qualified import permitted
from .reader import CAP, Head


def test_numbered_sentence_fragments_and_real_markup():
    assert not permitted(Head(0, 2, "Section 4.3, we rederive the equations"))
    assert not permitted(Head(0, 2, "85 technical standards focus on deployment"))
    assert permitted(Head(0, 2, "4.3 Compliance Checks"))
    assert permitted(Head(0, 2, "## What is the common interpretation?"))


def test_cli_exposes_same_costs_and_opens_a_verified_original(tmp_path):
    path = tmp_path / "observations.md"
    path.write_text(
        "# Observations\n\n"
        + "\n".join(f"## Result {i}\n" + ("Each reading uses the same time interval. " * 20) for i in range(9))
    )
    q = "How are the readings compared?"
    a, menu_a, opened, remaining = inspect(path, q, "headings", ["H1M"], Encoder())
    b, menu_b, _, _ = inspect(path, q, "windows", [], Encoder())
    assert a == b
    assert [s.split(" | ")[:2] for s in menu_a.splitlines()] == [s.split(" | ")[:2] for s in menu_b.splitlines()]
    assert remaining + a["tokens"] + opened[0][1]["tokens"] == CAP
    s = opened[0][1]["sources"][0]
    assert path.read_text()[s["absolute_start"] : s["absolute_end"]] == s["text"]
    with pytest.raises(ValueError, match="distinct"):
        inspect(path, q, "headings", ["H1N", "H1N"], Encoder())
