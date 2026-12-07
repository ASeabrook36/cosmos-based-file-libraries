import json

import pytest
import tiktoken

from demo.structure_visibility.score_trial import SourceKey, report, score_trace


@pytest.fixture
def key(tmp_path):
    corpus = tmp_path / "corpus"
    ev = tmp_path / "evaluation"
    corpus.mkdir()
    ev.mkdir()
    (corpus / "book.md").write_text("A\nB\nC\n")
    (corpus / "other.md").write_text("B\nZ\n")

    def ref(doc, n, text):
        return {"document": doc, "start_line": n, "end_line": n, "quote": text}

    claims = [
        {"id": "fact", "alternatives": [[ref("book.md", 1, "A"), ref("book.md", 2, "B")], [ref("other.md", 2, "Z")]]},
        {"id": "condition", "alternatives": [[ref("book.md", 3, "C")]]},
    ]
    (ev / "gold.json").write_text(json.dumps([{"id": "Q", "claims": claims}]))
    return SourceKey(tmp_path)


def observed(key, doc, lo, hi, step):
    return {
        "packet": {
            "view": "\n".join(key.lines[doc][lo - 1 : hi]),
            "evidence": [{"document": doc, "start_line": lo, "end_line": hi, "source_sha256": key.hashes[doc]}],
        },
        "elapsedMs": step * 1000,
        "usageToIssue": {"input_tokens": step * 100, "output_tokens": step * 10},
    }


def row(arm, observations):
    return {
        "id": "Q",
        "repeat": 1,
        "arm": arm,
        "observations": observations,
        "totalElapsedMs": 4000,
        "totalUsage": {"input_tokens": 345, "output_tokens": 5, "cached_input_tokens": 100},
    }


def test_coverage_accumulates_real_lines_only(key):
    start = observed(key, "book.md", 1, 1, 0)
    start["packet"]["view"] += "\nB\nC"
    wrong = observed(key, "other.md", 1, 1, 1)
    finish = observed(key, "book.md", 2, 3, 2)
    enc = tiktoken.get_encoding("cl100k_base")
    a = score_trace(key, row("flat", [start, wrong, finish]), enc)
    assert a["history"][0]["covered"] == a["history"][1]["covered"] == []
    assert a["firstComplete"]["step"] == 2 and a["firstComplete"]["providerTokensToIssue"] == 220
    assert a["sessionTokens"] == 350
    b = score_trace(key, row("structure", [start, wrong]), enc)
    scores = report([a, b])
    assert scores["outcomes"] == {"flatOnly": 1}
    assert scores["comparisons"]["bothComplete"]["elapsedMs"]["n"] == 0
    assert scores["arms"]["flat"]["completedBySourceResponse"] == [0, 0, 1, 1]


def test_alternative_and_hash_guard(key):
    enc = tiktoken.get_encoding("cl100k_base")
    alt = observed(key, "other.md", 2, 2, 0)
    end = observed(key, "book.md", 3, 3, 1)
    assert score_trace(key, row("flat", [alt, end]), enc)["firstComplete"]["step"] == 1
    alt["packet"]["evidence"][0]["source_sha256"] = "bad"
    with pytest.raises(AssertionError):
        key.delivered(alt["packet"])
    end["packet"]["view"] = "Navigation label"
    with pytest.raises(AssertionError):
        key.delivered(end["packet"])
