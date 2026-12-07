"""One actual mixed-directory MCP session sharing search scope across formats."""

import shutil
from pathlib import Path

import pytest

from demo.library_transfer.linked_tables.html_mixed_replay import MixedClient
from demo.library_transfer.linked_tables.html_search import compact
from demo.library_transfer.reader.engine import tokens


def test_one_mixed_index_authorized_tools_source_changes_and_scope(tmp_path):
    raw = tmp_path / "library"
    raw.mkdir()
    demos = Path(__file__).resolve().parents[2]
    sheet = "seed-intake.xlsx"
    word = "breakdown.docx"
    shutil.copyfile(demos / "source_context/cell_citation_transfer/originals" / sheet, raw / sheet)
    shutil.copyfile(demos / "table_citation_lab/native/originals" / word, raw / word)
    (raw / "shipping.html").write_text(
        "<table><caption>Harbor schedules</caption><tr><th>Vessel</th><th>Dock</th></tr>"
        '<tr><td>Calypso</td><td><a href="directory.html#copper">Copper Quay</a></td></tr></table>'
    )
    (raw / "directory.html").write_text(
        '<h2 id="copper">Copper Quay</h2><p>Its quay superintendent is Elena Sandoval.</p>'
        '<h2>Other</h2><p><a href="private.html#copper">Prior entry</a></p>'
    )
    (raw / "competitor.txt").write_text(
        "Harrier Cress is the name of a store near the Calypso office.\n"
        "Mira opens the bakery at sunrise.\nThe bakery has a copper clock."
    )
    (raw / "private.html").write_text('<p id="copper">Excluded secret code 91827</p>')
    allowed = ("shipping.html", "directory.html", sheet, word, "competitor.txt")
    with MixedClient(raw, tmp_path / "cache.sqlite", allowed) as rpc:
        tools = {t["name"] for t in rpc.request("tools/list")["tools"]}
        assert tools == {"search_library", "open_evidence", "open_worksheet_cell", "open_source", "follow_link"}
        q = "Who is the quay superintendent for the dock the vessel Calypso uses?"
        h = rpc.call("search_library", query=q)
        assert h["route"] == "linked then passage"
        e = h["relation"]
        linked = rpc.call("follow_link", edge_id=e["edge_id"], target_id=e["target_id"])
        assert linked["source"]["document"] == "shipping.html" and linked["target"]["document"] == "directory.html"
        assert (
            e["source_revision"] == linked["source"]["revision"]
            and e["target_revision"] == linked["target"]["revision"]
        )
        assert h["payloadTokens"] == tokens(compact(h)) and h["evidenceTokens"] <= 900
        for mode in ("passage", "nearby"):
            plain = rpc.call("search_library", query=q, mode=mode)
            assert plain["route"] == mode and plain["relation"] is None
        sc = rpc.call("search_library", query=q, document="shipping.html")
        assert sc["route"] == "passage" and all(hit["original"]["file"] == "shipping.html" for hit in sc["hits"])
        assert all(
            loc["location"]["htmlUnit"] in hit["htmlUnits"] for hit in sc["hits"] for loc in hit["nativeLocations"]
        )
        s = rpc.call("search_library", query="What is in the Harrier Cress seed intake workbook?")
        sh = next(v for v in s["hits"] if v.get("worksheetCell"))
        params = dict(document=sh["document"], revision=s["revisions"][sh["document"]], cell="C7")
        cell = rpc.call("open_worksheet_cell", **params)
        assert (
            cell["rowLabel"] == {"A7": "Harrier Cress"} and cell["value"] == {"C7": "1"} and len(cell["headers"]) == 3
        )
        w = rpc.call("search_library", query="breakfast dinner meal amounts in the breakdown")
        hit, offer = next(
            (v, o) for v in w["hits"] if v["original"]["file"] == word for o in v["offers"] if o["kind"] == "table"
        )
        r = rpc.call(
            "open_evidence",
            document=hit["document"],
            revision=w["revisions"][hit["document"]],
            handle=offer["handle"],
            anchor_line=offer["anchorLine"],
        )
        assert [x["role"] for x in r["nativeLocations"]] == ["header", "data"]
        s = rpc.call("search_library", query="When does Mira open the bakery?", document="competitor.txt")
        hit = s["hits"][0]
        o = hit["offers"][0]
        near = rpc.call(
            "open_evidence",
            document=hit["document"],
            revision=s["revisions"][hit["document"]],
            handle=o["handle"],
            anchor_line=o["anchorLine"],
        )
        assert near["nativeLocations"][0]["file"] == "competitor.txt" and "sunrise" in near["evidence"]
        forbidden = rpc.call("search_library", query="prior entry", document="directory.html")
        bindings = [rpc.call("open_source", unit_id=i) for hit in forbidden["hits"] for i in hit["htmlUnits"]]
        edge = next(e for u in bindings for e in u["outgoing"] if e["href"].startswith("private.html"))
        denied = rpc.call("follow_link", edge_id=edge["id"])
        assert denied["targets"] == [] and denied["link"]["target_document"] is None
        with pytest.raises(ValueError):
            rpc.call("search_library", query="private code", document="private.html")
        (raw / "directory.html").write_text("<p>edited</p>")
        with pytest.raises(ValueError):
            rpc.call("follow_link", edge_id=e["edge_id"], target_id=e["target_id"])
        (raw / sheet).write_bytes(b"edited")
        with pytest.raises(ValueError):
            rpc.call("open_worksheet_cell", **params)


def test_short_mcp_handles_verify_version_and_expire_across_sessions(tmp_path):
    raw = tmp_path / "originals"
    raw.mkdir()
    (raw / "a.html").write_text('<p>Harbor berthing resolution <a href="b.html#p">quarantine site</a>.</p>')
    target = raw / "b.html"
    target.write_text("<p id=p>Harbor quarantine site is Sandstone Pier.</p>")
    cache = tmp_path / "v.sqlite"
    with MixedClient(raw, cache, full_tools=False) as rpc:
        assert {t["name"] for t in rpc.request("tools/list")["tools"]} == {"search_library", "open_result"}
        result = rpc.call("search_library", query="What quarantine site does the harbor berthing resolution specify?")
        evidence = rpc.last_display.split("\n\nOpen\n", 1)[0]
        assert "Sandstone" in evidence
        ref = next(i["ref"] for i in result["openings"] if i["kind"] == "linked pair")
        result = rpc.call("open_result", ref=ref)
        assert result["source"]["document"] == "a.html" and result["target"]["document"] == "b.html"
        assert "bytes" in rpc.last_display and "Sandstone Pier" in rpc.last_display
        target.write_text("<p id=p>Revised assignment</p>")
        with pytest.raises(ValueError, match="revision changed"):
            rpc.call("open_result", ref=ref)
    with MixedClient(raw, cache, full_tools=False) as new:
        with pytest.raises(ValueError, match="expired"):
            new.call("open_result", ref=ref)
