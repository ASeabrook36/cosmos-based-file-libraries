import hashlib
import re

import pytest

from demo.structure_visibility.reader import ARMS, OUTLINE_ENTRIES, PASSAGE_TOKENS, READ_TOKENS, Library


@pytest.fixture
def library(tmp_path):
    (tmp_path / "guide.md").write_text(
        "# Transfer manual\n\nOverview.\n\n## First rule\n\nCarry the amber ticket.\n\n"
        "### Supplement\n\nOnly the blue gate accepts an amber ticket.\n\n## First rule\n\nUse the silver gate.\n"
    )
    (tmp_path / "register.md").write_text("# Register\r\n\r\n## Gate duties\r\n\r\nAmber tickets use seal 5.\r\n")
    (tmp_path / "slip.md").write_text("Loose text without headings, for the violet gate.")
    reader = Library(tmp_path)
    try:
        yield reader
    finally:
        reader.close()


def test_exact_source_and_ids_in_both_search_views(library):
    for scope in [None, *(n.id for n in library.nodes.values() if n.kind != "passage")]:
        for query in ("amber ticket", "gate", "silver", "what?", "~~~~"):
            args = {"query": query}
            if scope:
                args["scope"] = scope
            flat, structured = (library.call(arm, "search", args) for arm in ARMS)
            assert flat["hits"] == structured["hits"]
            assert flat["evidence"] == structured["evidence"]
            for packet in [flat, structured]:
                prev = -1
                for hit, trace in zip(packet["hits"], packet["evidence"], strict=True):
                    original = library.nodes[hit["passage_id"]]
                    assert trace == original.trace(original.start, original.end)
                    assert {k: hit[k] for k in trace} == trace
                    assert original.tokens <= PASSAGE_TOKENS
                    after = packet["view"].index(original.excerpt(original.start, original.end), prev + 1)
                    assert after > prev
                    prev = after
                    assert all(hit[k] in packet["view"] for k in ["document_id", "section_id", "passage_id"])
                    assert hashlib.sha256("".join(original.doc.lines).encode()).hexdigest() == trace["source_sha256"]
            if flat["hits"]:
                assert " tokens" not in flat["view"] and " tokens" in structured["view"]
    with pytest.raises(ValueError, match="Scope"):
        library.call("flat", "search", {"query": "gate", "scope": "Q45"})


def test_subtree_respects_duplicate_titles_and_headingless_inputs(library):
    first, other = [n for n in library.nodes.values() if n.kind == "section" and n.path[-1] == "First rule"]
    for arm in ARMS:
        report = library.call(arm, "read", {"id": first.id})
        assert "blue gate" in report["view"] and "silver gate" not in report["view"]
        assert "silver" in library.call(arm, "read", {"id": other.id})["view"]
        assert first.tokens == len(library.tokenizer.encode(first.doc.read(first.start, first.end)))
        (hit,) = library.call(arm, "search", {"query": "violet"})["hits"]
        assert hit["document_id"] == hit["section_id"]
        assert "violet" in library.call(arm, "read", {"id": hit["document_id"]})["view"]
        for node in library.nodes.values():
            assert library.call("flat", "read", {"id": node.id}) == library.call("structure", "read", {"id": node.id})
            if node.kind == "passage":
                continue
            a, b = (library.call(view, "outline", {"scope": node.id}) for view in ARMS)
            assert a == b and a["evidence"] == []


def test_read_pagination_returns_only_complete_delivered_lines(tmp_path):
    text = "# Ledger\n\n" + ("Save the original invoice. " * 5 + "\n\n") * 65
    (tmp_path / "ledger.md").write_text(text)
    lib = Library(tmp_path)
    try:
        a, b = (lib.call(arm, "read", {"id": "D01"}) for arm in ARMS)
        assert a == b
        pointer = 1
        pieces = []
        while True:
            a, b = (lib.call(arm, "read", {"id": "D01", "start_line": pointer}) for arm in ARMS)
            assert a == b
            (hit,) = a["evidence"]
            assert hit["start_line"] == pointer
            end = hit["end_line"]
            doc = lib.nodes["D01"].doc
            original = doc.read(pointer, end)
            assert original in a["view"] and len(lib.tokenizer.encode(original)) <= READ_TOKENS
            pieces.append(original)
            if end == len(doc.lines):
                break
            pointer = int(re.search(r"next_start_line=(\d+)$", a["view"])[1])
            assert pointer == end + 1
        assert "".join(pieces) == text
        parent = lib.call("flat", "search", {"query": "invoice"})["hits"][0]["section_id"]
        outline = lib.call("structure", "outline", {"scope": parent})
        assert f"next_cursor={OUTLINE_ENTRIES}" in outline["view"] and not outline["evidence"]
        assert "P0033" in lib.call("flat", "outline", {"scope": parent, "cursor": OUTLINE_ENTRIES})["view"]
    finally:
        lib.close()


@pytest.mark.parametrize(
    "name,args",
    [
        ("search", {"query": " "}),
        ("search", {"query": 3}),
        ("read", {"id": "x"}),
        ("read", {"id": "D01", "start_line": True}),
        ("read", {"id": "D01", "max_tokens": 0}),
        ("read", {"id": "D01", "max_tokens": 1}),
        ("outline", {"cursor": -1}),
        ("outline", {"x": False}),
    ],
)
def test_both_arms_reject_bad_calls_identically(library, name, args):
    errors = []
    for arm in ARMS:
        with pytest.raises(ValueError) as exc:
            library.call(arm, name, args)
        errors.append(str(exc.value))
    assert errors[0] == errors[1]
