import pytest

from fli_demo.table_answer_client import TableAnswerClient


def test_raw_search_and_post_answer_open_are_distinct(tmp_path):
    doc = tmp_path / "tariffs.md"
    doc.write_text("# Tariffs\n\n| Region | Rate (EUR) |\n|---|---|\n| Amber | 27 |\n")
    with TableAnswerClient(tmp_path, "demo") as reader:
        assert not reader.bind("27 EUR [tariffs.md:L5].")["links"]
        packet = reader.search("Amber tariffs rate")
        assert set(packet).isdisjoint({"rowCitations", "citationGuide"})
        binding = reader.bind("27 EUR [tariffs.md:L5].")
    with TableAnswerClient(tmp_path, "demo") as fresh:
        assert fresh.open(binding, 1)["header"]["text"] == "| Region | Rate (EUR) |\n"
        with pytest.raises(ValueError):
            fresh.open(binding, 0)
    with TableAnswerClient(tmp_path, "another") as another, pytest.raises(ValueError):
        another.open(binding, 1)


@pytest.mark.parametrize(
    "bad",
    [
        "[obsolete tariffs.md:L5]",
        "[tariffs.md:L5 - line 123]",
        "[tariffs.md:L5.4]",
        "The count in tariffs.md: 5 units.",
        "https://host/tariffs.md:L5",
        "[tariffs.md:L5/99]",
    ],
)
def test_refuse_partial_or_ambiguous_references(tmp_path, bad):
    (tmp_path / "tariffs.md").write_text("# Tariffs\n\n| Region | Rate |\n|---|---|\n| Amber | 27 |\n")
    with TableAnswerClient(tmp_path, "demo") as client:
        client.search("Amber tariffs")
        assert not client.bind(bad)["links"]


def test_same_file_citation_list_is_all_or_nothing(tmp_path):
    (tmp_path / "tariffs.md").write_text("# Tariffs\n\n| Region | Rate |\n|---|---|\n| Amber | 27 |\n| Aqua | 32 |\n")
    with TableAnswerClient(tmp_path, "demo") as client:
        client.search("Amber and Aqua tariffs")
        for text in ("[tariffs.md:L5, L6]", "(tariffs.md, lines 5 and 6)"):
            saved = client.bind(text)
            assert [client.open(saved, n)["row"]["start_line"] for n in (1, 2)] == [5, 6]
        assert not client.bind("[tariffs.md:L5 to L6]")["links"]
        assert not client.bind("[tariffs.md:L5, L9]")["links"]
