import asyncio

from demo.library_transfer.current_baseline.engine import locate_chunks, pack
from demo.library_transfer.reader.engine import tokens
from fli.chunking import Chunker, TiktokenTokenizer
from fli.extraction import extract


def test_complete_production_chunks_and_clipped_original_receipts(tmp_path):
    doc = tmp_path / "native.md"
    body = " ".join(f"Sentence {x} describes this section of the report." for x in range(160))
    doc.write_text(
        "# Original title\n\n## Policy\n\n"
        + body
        + "\n\n## Exemptions\n\nA different policy applies to summer interns.\n"
    )
    ex = asyncio.run(extract(doc.read_bytes(), filename=doc.name, content_type="text/markdown", ocr=None))
    direct = Chunker(TiktokenTokenizer()).chunk(ex.sections)
    _, chunks, _, _ = locate_chunks(doc, tmp_path)
    assert [z.text for z in direct] == [z.text for z in chunks]
    assert len(chunks) > 3 and chunks[1].text.startswith("Policy\n")
    p = pack(chunks, [0, 0, 1, 1, 2], 550)
    assert p["chunks"][-1]["clipped"] and len(p["chunks"]) == 2
    assert p["tokens"] == tokens(p["text"]) <= 550
    original = doc.read_text().splitlines()
    for s in p["sources"]:
        assert original[s["start_line"] - 1][s["start_char"] : s["end_char"]] == s["text"]
        assert s["text"] in p["text"]
