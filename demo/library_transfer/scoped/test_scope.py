from demo.library_transfer.reader.test_reader import TestEncoder as Encoder

from .reader import Resolver, ScopedLibrary


def test_resolution_safety_and_longest_matching_title():
    titles = {"a.md": "Sales", "b.md": "Sales. Domestic", "copy.md": "Intro", "dup.md": "intro", "stale.md": "Other"}
    resolver = Resolver(titles, {name: {"title": value} for name, value in titles.items() if name != "stale.md"})
    r = resolver.resolve("Source: SALES. Domestic. How much?")
    assert (r.query, r.document) == ("How much?", "b.md")
    assert resolver.resolve("According to “Sales”, how much?").document == "a.md"
    for query in [
        "What about sales?",
        "Source: Intro. Who?",
        "Source: Inexistent. Why?",
        "Source: Other. Who?",
        "Source: Sales.",
    ]:
        assert resolver.resolve(query).query == query
        assert resolver.resolve(query).document is None


def test_scope_restricts_all_receipts_before_ranking_and_falls_back(tmp_path):
    (tmp_path / "one.md").write_text("# North office\n## Desk\nThe chairs are green.")
    (tmp_path / "two.md").write_text("# South office\n## Desk\nThe chairs are blue.")
    lib = ScopedLibrary(tmp_path, Encoder(), {"one.md": {"title": "North office"}, "two.md": {"title": "South office"}})
    try:
        for arm in ["flat", "nearby", "structure", "aliases"]:
            scoped = lib.packet("Source: North office. Are the chairs blue?", arm, 200)
            assert {r["document"] for r in scoped["sources"]} == {"one.md"}
            assert scoped["searchQuery"] == "Are the chairs blue?"
            assert "green" in scoped["text"] and "blue" not in scoped["text"]
            no_scope = "Source: Unknown office. Are the chairs blue?"
            assert lib.packet(no_scope, arm)["text"] == lib.global_index.packet(no_scope, arm)["text"]
    finally:
        lib.close()
