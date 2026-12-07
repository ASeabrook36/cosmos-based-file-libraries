from types import SimpleNamespace

from demo.library_transfer.current_baseline.crop import crop
from demo.library_transfer.current_baseline.engine import locate_chunks, tokens
from demo.library_transfer.current_baseline.format_coverage import adjusted


def test_allowed_formatting_preserves_numeric_signs_and_internal_quotes():
    text = '### Margin\nAmount -2.45% for "A" shares. He said "yes." Next condition applies.'
    coordinates = SimpleNamespace(texts={"d": text}, proofs={"q": [[("d", 0, len(text))]]})
    cleared = adjusted(coordinates)
    selected = "".join(text[a:b] for _, a, b in cleared.proofs["q"][0])
    assert selected.startswith(" Margin") and '-2.45% for "A" shares' in selected
    assert '"yes. Next' in selected and "Next condition applies." in selected


def test_query_crop_uses_contiguous_original_body_and_preserves_citing_offsets(tmp_path):
    lines = [f"Ordinary observation {n} concerns record processing." for n in range(46)]
    lines.extend(
        ["Very rare cassowary sightings were recorded in the northern range.", "A routine follow-up finished."]
    )
    p = tmp_path / "field.md"
    p.write_text("# Survey\n\n" + "\n".join(lines))
    _, chunks, _, _ = locate_chunks(p, tmp_path)
    target = next(z for z in chunks if "cassowary" in z.text)
    first = crop(target, "Where were rare cassowary sightings?", "leading", limit=100)
    chosen = crop(target, "Where were rare cassowary sightings?", "centered", limit=100)
    assert "cassowary" not in first.text and "cassowary" in chosen.text
    assert chosen.heading == first.heading == "Survey" and tokens(chosen.text) <= 100
    for piece in chosen.pieces:
        original = p.read_text().splitlines()[piece.line - 1]
        assert original[piece.column : piece.column + piece.end - piece.start] == chosen.text[piece.start : piece.end]
