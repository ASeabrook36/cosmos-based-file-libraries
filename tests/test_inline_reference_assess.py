import json

import pytest

from demo.inline_reference.assess import source_coordinates
from demo.structure_visibility.score_trial import SourceKey


def test_short_gold_quote_still_requires_the_correct_whole_line(tmp_path):
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus/register.md").write_text(
        "# Service Register\nQ2 requires the gilt clasp. Recheck the tongue.\n"
    )
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    span = {"document": "register.md", "start_line": 2, "end_line": 2, "quote": "requires the gilt clasp."}
    gold = [{"id": "q", "claims": [{"id": "f", "alternatives": [[span]]}]}]
    path = evaluation / "gold.json"
    path.write_text(json.dumps(gold))
    with source_coordinates(tmp_path) as view:
        key = SourceKey(view)
        assert key.claims["q"]["f"] == [{("register.md", 2)}]
        observed = {"view": span["quote"], "evidence": [{**span, "source_sha256": key.hashes["register.md"]}]}
        with pytest.raises(AssertionError):
            key.delivered(observed)
        observed["view"] = key.lines["register.md"][1]
        assert key.delivered(observed) == {("register.md", 2)}
    assert json.loads(path.read_bytes()) == gold
    span["quote"] = "A different clasp."
    path.write_text(json.dumps(gold))
    with pytest.raises(AssertionError), source_coordinates(tmp_path):
        pass
