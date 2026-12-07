"""The production build exposes the same original sources and only pays for reachable routes."""

import pytest

from demo.library_transfer.linked_tables.html_mixed_replay import MixedClient
from demo.library_transfer.linked_tables.html_production import OriginalHTMLUnits, allowed_files, production_server
from demo.library_transfer.linked_tables.html_search import HTMLSearch
from demo.library_transfer.reader import DenseEncoder


def test_link_ranker_built_only_for_resolvable_in_scope_distinct_sources(tmp_path):
    raw = tmp_path / "originals"
    raw.mkdir()
    (raw / "index.html").write_text(
        '<p id="p">Look at <a href="#p">this paragraph</a>, <a href="manual.html#rule">the rule</a> '
        'and <a href="outside.html">the outside manual</a>.</p>'
    )
    (raw / "manual.html").write_text('<p id="rule">The harbor desk opens at sunrise.</p>')
    cache = tmp_path / "vectors.sqlite"
    with DenseEncoder(cache) as encoder:
        with production_server(raw, encoder, ["index.html"]) as server:
            assert isinstance(server.html.index, OriginalHTMLUnits)
            assert not hasattr(server.engine, "doc_index")
            for edge in server.adapter.links:
                res = server.call("follow_link", {"edge_id": edge.id})
                assert bool(res["targets"]) == (edge.href == "#p")
            with pytest.raises(ValueError, match="unauthorized"):
                server.call("search_library", {"query": "desk", "document": "manual.html"})
        with production_server(raw, encoder) as server:
            assert isinstance(server.html.index, HTMLSearch)
            edge = next(e for e in server.adapter.links if e.href == "manual.html#rule")
            args = {"edge_id": edge.id, "target_id": edge.target_ids[0]}
            result = server.call("follow_link", args)
            assert result["target"]["text"] == "The harbor desk opens at sunrise."
            (raw / "manual.html").write_text("<p>Edited</p>")
            with pytest.raises(ValueError, match="revision changed"):
                server.call("follow_link", args)


def test_stdio_compact_reopens_original_before_edit_and_refuses_changed_revision(tmp_path):
    raw = tmp_path / "originals"
    raw.mkdir()
    page = raw / "only.html"
    page.write_text("<p>Supplier Maple Marina charges ten credits for a day pass.</p>")
    client = MixedClient(raw, tmp_path / "vectors.sqlite", full_tools=False)
    client.command[2] = "demo.library_transfer.linked_tables.html_production"
    with client as rpc:
        assert {x["name"] for x in rpc.request("tools/list")["tools"]} == {"search_library", "open_result"}
        result = rpc.call("search_library", query="How much is a Maple Marina day pass?")
        ref = next(o["ref"] for o in result["openings"] if o["kind"] == "HTML prose")
        sr = rpc.call("open_result", ref=ref)
        lo, hi = sr["raw_bytes"]
        assert page.read_bytes()[lo:hi] == sr["raw_html"].encode()
        page.write_text("<p>Prices have changed.</p>")
        with pytest.raises(ValueError, match="revision changed"):
            rpc.call("open_result", ref=ref)


def test_scoped_authorization_rejects_symlinks_and_outside_paths(tmp_path):
    root = tmp_path / "lib"
    root.mkdir()
    target = tmp_path / "secret.txt"
    target.write_text("Outside")
    (root / "alias.txt").symlink_to(target)
    for path in ("../secret.txt", str(target), "./alias.txt", "alias.txt"):
        with pytest.raises(ValueError):
            allowed_files(root, [path])
    assert allowed_files(root, []) == set()
