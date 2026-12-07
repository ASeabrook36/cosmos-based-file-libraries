"""Regression checks for independent source receipts, scoped reference resolution, and table contexts."""

from collections import defaultdict

from demo.library_transfer.claim_evidence.reader import Packet

from .index import link_sources
from .reader import Library, row_key


def page(path, text):
    return dict(
        title=path,
        text=text,
        format="txt",
        atoms=[dict(id="a", kind="line", start=0, end=len(text), context=[], location={})],
    )


def test_literal_references_reject_ambiguous_or_unresolved_paths():
    docs = [
        page("a/note.txt", "See ./plan.csv. Also unknown/plan.csv and data.json.bak."),
        page("a/plan.csv", "local"),
        page("b/plan.csv", "other"),
        page("b/data.json", "other"),
        page("z/note.txt", "See plan.csv, ./data.json and a/plan.csv."),
    ]
    link_sources(docs)
    first = docs[0]["atoms"][0]["references"]
    assert len(first) == 1 and first[0][0] == 1
    second = docs[4]["atoms"][0]["references"]
    assert len(second) == 1 and second[0][0] == 1
    _, a, b = second[0]
    assert docs[4]["text"][a:b] == "a/plan.csv"


def test_bundle_reopens_complete_row_and_its_two_headers():
    pieces = ["Team", "Limit", "Amber", "30"]
    atoms, cursor = [], 0
    for i, value in enumerate(pieces):
        atom = dict(
            id=str(i),
            kind="table_header" if i < 2 else "cell",
            start=cursor,
            end=cursor + len(value),
            context=[] if i < 2 else (["0"] if i == 2 else ["1", "2"]),
            location=dict(type="csv", row=1 + i // 2, column=1 + i % 2),
        )
        atoms.append(atom)
        cursor += len(value) + 1
    lib = object.__new__(Library)
    lib.docs = [dict(title="intake/limits.csv", format="csv", text="Team\tLimit\nAmber\t30", atoms=atoms)]
    lib.maps = [{a["id"]: i for i, a in enumerate(atoms)}]
    lib.rows = [defaultdict(list)]
    for i, a in enumerate(atoms):
        lib.rows[0][row_key(a)].append(i)
    p = Packet(lib.docs)
    events = []
    assert lib.bundle(p, 0, 3, 100, events)
    assert {lib.docs[d]["text"][a:b] for d, a, b in p.blocks[0]} == set(pieces)
    assert p.used <= 100 and events[0]["kind"] == "row"
    assert not lib.bundle(p, 0, 3, 100, events)
    assert not lib.bundle(Packet(lib.docs), 0, 3, 2, [])
