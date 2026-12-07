from pathlib import Path

from demo.library_transfer.eval.service_parity import client


def test_combined_reader_routes_on_original_sources_and_opens_both_dates(tmp_path):
    root = Path(__file__).resolve().parents[2]
    original = root / "records/library-transfer-20261206/native-financial-fixture/corpus/finance-7bbb5ae226.md"
    corpus = tmp_path / "library"
    corpus.mkdir()
    mixed = corpus / original.name
    mixed.write_bytes(original.read_bytes())
    rows = [s for s in mixed.read_text().splitlines() if s.startswith("| ")]
    pure = corpus / "inventory.md"
    pure.write_text("# Inventory register\n" + "\n".join(rows) + "\n")
    (corpus / "station.md").write_text("# Gable Station\nThe observation station opened in 1984.\n")
    (corpus / "survey.md").write_text("# Ridge Survey\nThe Ridge Survey measurements came from Gable Station.\n")
    query = "What was the percentage change in work-in-process from 2018 to 2019?"
    with client(corpus, "source_context", tmp_path / "vectors.sqlite") as call:

        def read(tool, **args):
            return call(tool, args)["structuredContent"]

        assert read("search_library", query="Which station recorded the Ridge Survey?")["readingStrategy"] == "linked"
        assert read("search_library", query="When did observations start?")["readingStrategy"] == "nearby"
        assert read("search_library", query=query, document=mixed.name, max_tokens=160)["readingStrategy"] == "nearby"
        assert read("search_library", query=query, document=pure.name, max_tokens=900)["readingStrategy"] == "nearby"
        assert (
            read("search_library", query=query, document=pure.name, max_tokens=160)["readingStrategy"] == "table_rows"
        )
        table = read("search_table_rows", query=query, document=mixed.name, max_tokens=160)
        assert table["readingStrategy"] == "table_rows" and table["evidenceTokens"] <= 160
        assert "2,370" in table["evidence"] and "2,929" in table["evidence"]
        handle = next(h for h in table["tableCitations"] if h["rowLine"] == 6)["citation"]
        opened = read("open_table_citation", citation=handle)
        assert all(s in opened["evidence"] for s in ("2018", "2019", "thousands", "Work-in-process", "2,370", "2,929"))
        assert call("search_table_rows", {"query": query, "document": "station.md"})["isError"]
        mixed.write_text("# Replacement\nA new revision.\n")
        assert call("open_table_citation", {"citation": handle})["isError"]
        assert call("search_table_rows", {"query": query, "document": mixed.name})["isError"]
