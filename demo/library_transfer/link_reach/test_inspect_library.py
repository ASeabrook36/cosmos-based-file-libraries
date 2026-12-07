from demo.library_transfer.link_reach.inspect_library import inspect


def test_authored_titles_real_edges_and_explicit_file_scope(tmp_path):
    (tmp_path / "guide.md").write_text("# Tidal Observatory\nThe survey used the Central Ledger.\n")
    (tmp_path / "register.md").write_text("# Central Ledger\n| Site | Date |\n| --- | --- |\n| North | 2021 |\n")
    (tmp_path / "invented-name.txt").write_text("A document with no heading.\n")
    (tmp_path / "duplicate-one.md").write_text("# Duplicate Title\nStored separately.\n")
    (tmp_path / "duplicate-two.md").write_text("# Duplicate Title\nA revised report.\n")
    (tmp_path / "unparsed.pdf").write_bytes(b"unprocessed fixture")
    questions = tmp_path / "questions.txt"
    questions.write_text(
        "How is the Central Ledger used?\nSource: Central Ledger. What is the site date?\n"
        "What about invented-name?\nWhere is Duplicate Title?\n"
    )
    result = inspect(tmp_path, questions)
    assert result["sourceFiles"] == 5
    assert result["authoredTitles"] == 4
    assert result["filesParticipatingInTitleMentions"] == 2
    assert result["rowsWithVerifiedHeaderCitations"] == 1
    assert result["skippedFileTypes"] == {".pdf": 1}
    assert [r["reader"] for r in result["routes"]] == ["linked", "nearby", "nearby", "nearby"]
    assert result["routes"][1]["scopedDocument"] == "register.md"
    assert result["linkedGainCeilingPercentagePoints"] == 25


def test_selective_index_never_follows_an_unheaded_filename(tmp_path):
    from demo.library_transfer.reader import DenseEncoder, Engine
    from demo.library_transfer.service import verified_link_index

    (tmp_path / "overview.md").write_text("# Site Manual\nRead the Central Ledger and Untitled Ledger.\n")
    (tmp_path / "canonical.md").write_text("# Central Ledger\nThe original closing balance.\n")
    (tmp_path / "Untitled Ledger.txt").write_text("Unrelated copied prose.\n")
    with DenseEncoder() as encoder:
        source = Engine(tmp_path, encoder)
        links = verified_link_index(source)
        try:
            assert source.titles["Untitled Ledger.txt"] == "Untitled Ledger"
            assert links.names.match("Central Ledger and Untitled Ledger") == ["canonical.md"]
            assert {doc for _, doc in links.edges} == {"canonical.md"}
        finally:
            links.close()
            source.close()
