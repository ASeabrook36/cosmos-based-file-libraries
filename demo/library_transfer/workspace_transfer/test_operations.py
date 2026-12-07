import copy

import pytest

from demo.library_transfer.workspace_transfer.operations import Catalog, reopen


def sample(path, values):
    doc = dict(id=path, title=path, format="xlsx", revision=path, status="readable", atoms=[])
    pieces = []
    offset = 0
    for kind, value, location, ctx in values:
        doc["atoms"].append(
            dict(kind=kind, start=offset, end=offset + len(value), id=str(len(pieces)), context=ctx, location=location)
        )
        pieces.append(value)
        offset += len(value) + 1
    doc["text"] = "\n".join(pieces)
    return doc


def book():
    values = []
    for sheet, good in (("Summer", True), ("Winter", False)):
        values.append(("sheet", sheet, dict(type="sheet", sheet=sheet), []))
        for r, row in enumerate([("Station", "Wind", "Inspector"), ("Hill", "21", "Eve"), ("Vale", "17", "")], 1):
            for c, value in enumerate(row, 1):
                if value:
                    values.append(
                        (
                            "table_header" if good and r == 1 else "cell",
                            value,
                            dict(type="cell", sheet=sheet, row=r, column=c),
                            [],
                        )
                    )
    return sample("files/measurements.xlsx", values)


def test_scope_bound_and_uncalculable_named_sheet():
    cat = Catalog([book()])
    q = "How many data rows are in the Summer worksheet of measurements.xlsx?"
    assert cat.propose(q, set()) is None
    proposal = cat.propose(q, {0})
    assert proposal["answer"] == 2 and reopen(cat, proposal)
    with pytest.raises(ValueError):
        reopen(cat, {**proposal, "answer": 22})
    assert cat.propose(q.replace("Summer", "Winter"), {0}) is None
    assert cat.propose("Among the files required by the handoff, which file contains the Station field?", {0}) is None


def test_count_nonempty_requires_requested_column():
    cat = Catalog([book()])
    q = "In the Summer worksheet of measurements.xlsx, how many rows contain a non-empty 'Inspector' value?"
    result = cat.propose(q, {0})
    assert result and result["answer"] == 1 and reopen(cat, result)
    assert cat.propose(q.replace("Inspector", "unseen field"), {0}) is None


def test_locate_unique_original_or_abstain():
    p = sample("a.txt", [("line", "A silver pine stands here.", {"type": "text"}, [])])
    cat = Catalog([p])
    q = 'Which source contains the words "silver pine"?'
    v = cat.propose(q, {0})
    assert v["answer"] == "a.txt" and reopen(cat, v)
    b = copy.deepcopy(p)
    b.update(title="b.txt", id="b.txt")
    assert Catalog([p, b]).propose(q, {0}) is None
    assert cat.propose(q.replace("silver pine", "silver fir"), {0}) is None
    assert cat.propose(q.replace("words", "field"), {0}) is None


def test_label_and_value_stay_citable_together():
    doc = sample(
        "minutes.md",
        [
            ("key", "Record owner", {"type": "text", "line": 2, "start": 0}, []),
            ("value", "Akira", {"type": "text", "line": 2, "start": 13}, ["0"]),
        ],
    )
    v = Catalog([doc]).propose("What is the Record owner in minutes.md?", {0})
    assert v["answer"] == "Akira" and len(v["proof"]["locations"]) == 2 and reopen(Catalog([doc]), v)
