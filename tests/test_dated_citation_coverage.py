"""Catch false support from an equal number, a neighboring cell, a different date or an unseen range."""

from copy import deepcopy

import pytest

from demo.source_context.evaluation.score_dated_citations import STUDY, Edition, evaluate, from_line, load
from fli_demo.cited_worksheet_dates_mcp import CitedWorksheetDatesServer


@pytest.fixture(scope="module")
def audit():
    ed = Edition(STUDY)
    reader = CitedWorksheetDatesServer(STUDY / "corpus")
    cases = {}
    try:
        for q in load(STUDY / "evaluation/questions.json"):
            k = q["id"]
            packet = reader.call("search_passages", {"query": q["question"]})
            opened, offered = ed.delivered(packet)
            maps = {t: reader.call("resolve_cell_citation", {"citation": t}) for t in offered}
            tokens = ed.verified_tokens(opened, offered, maps)
            cases[k] = ed.keys["questions"][k], opened, tokens, maps
        yield ed, cases
    finally:
        reader.library.db.close()


def score(audit, case, refs, attached=None):
    ed, cases = audit
    key, opened, tokens, _ = cases[case]
    invalid = {r for r in refs if r not in tokens and from_line(r, opened) is None}
    evidence = {f"E{i}": {"locator": r, "evidence": None if r in invalid else {}} for i, r in enumerate(refs, 1)}
    linked = (
        attached
        if attached is not None
        else [[k for k, v in evidence.items() if v["evidence"] is not None]] * len(key["claims"])
    )
    grade = {
        "claims": [
            {"id": c["id"], "correct": True, "supported": bool(labels), "citations": labels}
            for c, labels in zip(key["claims"], linked, strict=True)
        ],
        "materialExtra": False,
    }
    trial = {
        "id": case,
        "method": "combined",
        "model": "test",
        "pass": not invalid and all(linked),
        "answer": " ".join(refs),
        "invalidCitations": list(invalid),
        "citations": evidence,
        "grade": grade,
    }
    return evaluate(trial, key, ed.alternatives, opened, tokens)


def test_scope_data_and_headers(audit):
    ed, cases = audit
    key, _, _, proofs = cases["K01"]
    cell = key["claims"][0]["cell"]
    (right,) = [t for t, p in proofs.items() if p["cell"][0] == cell]
    (wrong,) = [t for t, p in proofs.items() if p["cell"][0] != cell]
    result = score(audit, "K01", [right])
    assert result["fullySupported"] and not result["sameAnswerLinesOnly"]
    assert not score(audit, "K01", [wrong])["fullySupported"]
    assert not score(audit, "K01", ["kiln-shifts.xlsx.md:L10"])["fullySupported"]
    assert score(audit, "K01", ["kiln-shifts.xlsx.md:L3-L4", "kiln-shifts.xlsx.md:L10"])["sameAnswerLinesOnly"]
    # Same source file and a real issued token from another question, together with one valid answer reference.
    other = next(iter(cases["K03"][3]))
    assert score(audit, "K01", [right, other])["invalid"] == [other]
    assert score(audit, "K01", [right, "[cell-xyz]"])["invalid"] == ["[cell-xyz]"]
    assert not score(audit, "K01", [right, "[cell-xyz]"])["fullySupported"]
    packet = {
        "sources": [
            {
                "document": key["document"],
                "start_line": 3,
                "end_line": 3,
                "text": "modified",
                "source_sha256": ed.keys["documents"][key["document"]],
            }
        ]
    }
    with pytest.raises(AssertionError):
        ed.delivered(packet)


def test_unsupported_gaps_and_absences(audit):
    _, cases = audit
    assert from_line("x.md:L3-L5", {("x.md", 3): set(), ("x.md", 5): set(), ("y.md", 4): set()}) is None
    assert from_line("x.md:L5-L3", {}) is None
    assert not score(audit, "K06", ["kiln-shifts.xlsx.md:L4"])["fullySupported"]
    assert not score(audit, "K06", [next(iter(cases["K01"][3]))])["fullySupported"]
    assert score(audit, "K06", ["kiln-shifts.xlsx.md:L3-L4"])["fullySupported"]


def test_swapped_attachments_and_mismatched_revision(audit):
    ed, cases = audit
    key, opened, _, proofs = cases["K02"]
    refs = [next(t for t, p in proofs.items() if p["cell"][0] == c["cell"]) for c in key["claims"]]
    assert score(audit, "K02", refs, [["E1"], ["E2"]])["fullySupported"]
    swapped = score(audit, "K02", refs, [["E2"], ["E1"]])
    assert swapped["physicallyComplete"] and not swapped["fullySupported"]
    token, p = next(iter(proofs.items()))
    bad = deepcopy(p)
    bad["workbookSHA256"] = "0" * 64
    with pytest.raises(AssertionError):
        ed.verified_tokens(opened, {token: (key["document"], {})}, {token: bad})


def test_signed_change_can_use_correct_endpoints(audit):
    ed, cases = audit
    key, opened, _, _ = cases["K04"]
    alt = ed.alternatives["K04C1"]
    doc = key["document"]
    # Limit each citation to its endpoint. Citing the two actual full source lines would also cover the change cell.
    from demo.source_context.evaluation.score_dated_citations import requirements

    tokens = {f"[cell-{i:016x}]": requirements(doc, alt[side]) for i, side in enumerate(("start", "end"))}
    trial = {
        "id": "K04",
        "method": "combined",
        "model": "test",
        "answer": " ".join(tokens),
        "citations": {f"E{i}": {"locator": t, "evidence": {}} for i, t in enumerate(tokens, 1)},
        "invalidCitations": [],
        "pass": True,
        "grade": {
            "materialExtra": False,
            "claims": [{"id": "K04C1", "supported": True, "correct": True, "citations": ["E1", "E2"]}],
        },
    }
    row = evaluate(trial, key, ed.alternatives, opened, tokens)
    assert row["fullySupported"] and row["claims"][0]["attachedToClaim"] == "both endpoints"
    trial["grade"]["claims"][0]["citations"] = ["E1"]
    assert not evaluate(trial, key, ed.alternatives, opened, tokens)["fullySupported"]
