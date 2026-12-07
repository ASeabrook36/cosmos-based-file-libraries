import pytest

from . import compact
from .census import Piece, postings


def text(n, tag="word"):
    return " ".join(f"{tag}{i}" for i in range(n))


def example(strings):
    docs = [compact.SourceIndex(s) for s in strings]
    addresses = [compact.Passage(i, 0, len(s)) for i, s in enumerate(strings)]
    headers = [f"[p{i + 1}] revision {i + 1}" for i in range(len(docs))]
    return docs, addresses, headers


def test_can_restore_each_revision_after_an_inserted_exception():
    middle = text(170)
    src = [f"A {middle} effective 2021.", f"Extra introduction {middle} effective 2022 except Friday."]
    docs, spans, heads = example(src)
    initial, packed, removed, refs = compact.render(spans, docs, heads)
    assert refs and "⟦=1⟧" in packed and "except Friday" in packed
    assert compact.expand(packed) == initial
    assert removed != packed and compact.tokens(packed) < compact.tokens(initial)
    assert [d.revision for d in docs] == [compact.hashlib.sha256(s.encode()).hexdigest() for s in src]


def test_markers_unknown_to_encoder_never_interpreted_as_source_aliases():
    original = text(140) + " ⟦=77⟧"
    docs, spans, heads = example([original, original])
    plain, packed, _, refs = compact.render(spans, docs, heads)
    assert plain == packed and not refs
    with pytest.raises(ValueError):
        compact.expand(compact.LEGEND + "\n\n⟦=2⟧")


def test_distinguishes_modified_figure_and_only_shares_verified_words():
    p = text(100)
    tail = text(100, "tail")
    docs, spans, heads = example([p + " 75 " + tail, p + " 79 " + tail])
    plain, packed, _, refs = compact.render(spans, docs, heads)
    assert refs and " 75 " in packed and " 79 " in packed
    assert compact.expand(packed) == plain
    for group in refs:
        assert len({docs[spans[i].doc].text[a:b] for i, a, b in group["occurrences"]}) == 1


def test_duplicate_coordinates_and_hash_collisions_cannot_prove_a_copy():
    docs, spans, heads = example([text(110), text(110, "other")])
    docs[1].keys = docs[0].keys[: len(docs[1].keys)]
    docs[1].starts = docs[1].starts[: len(docs[1].keys)]
    docs[1].ends = docs[1].ends[: len(docs[1].keys)]
    assert not compact.render(spans, docs, heads)[3]
    assert not compact.render([spans[0], spans[0]], docs, heads)[3]
    parts = [Piece("one", 0, docs[0].text), Piece("one", 0, docs[0].text)]
    found, overlap = postings(parts, normalized=False)
    assert not found and overlap == len(docs[0].text)
