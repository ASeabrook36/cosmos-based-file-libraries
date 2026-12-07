from contextlib import closing

import pytest
from openpyxl import Workbook

from fli_demo.file_library_import import build
from fli_demo.native_table_citations_groups import NativeComparisonServer

QUERY = "In rates.xlsx, which has the largest rate across ID=27?"


def files(tmp_path, *, duplicate_sheet=False):
    src = tmp_path / "src"
    src.mkdir()
    wb = Workbook()
    sheet = wb.active
    sheet.title = "North"
    for row in [["ID", "Season", "Rate"], [27, "First", 40], [28, "Middle", 99], [27, "Last", 55]]:
        sheet.append(row)
    if duplicate_sheet:
        other = wb.copy_worksheet(sheet)
        other.title = "West"
    wb.save(src / "rates.xlsx")
    pub = tmp_path / "published"
    build(src, pub)
    return pub / "corpus", src


def test_group_reopens_exact_nonconsecutive_set_and_headers_after_restart(tmp_path):
    paths = files(tmp_path)
    with closing(NativeComparisonServer(*paths, library_id="a")) as server:
        init = {
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": 0,
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
        }
        server.handle(init)
        server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        packet = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "search_passages", "arguments": {"query": QUERY}},
            }
        )["result"]
        g = packet["structuredContent"]["completeGroup"]
        assert g["nativeRows"] == [2, 4]
        assert f"[{g['citation']}] cites that complete set" in packet["content"][0]["text"]
        binding = server.call("bind_answer_citations", {"answer": f"The rate is 55 [{g['citation']}]."})
        token = binding["citations"][g["citation"]]
    with closing(NativeComparisonServer(*paths, library_id="a")) as restarted:
        opened = restarted.call("open_row_citation", {"citation": g["citation"], "binding": binding})
        assert opened == restarted.call("open_row_citation", {"citation": token})
        assert opened["native"]["fieldHeader"] == {"address": "A1", "text": "ID"}
        assert [r["dataCells"][-1]["text"] for r in opened["native"]["members"]] == ["40", "55"]
        assert [s["start_line"] for s in opened["sources"]] == [1, 3, 5]
        with pytest.raises(ValueError, match="Altered"):
            restarted.call("open_row_citation", {"citation": token[:-1] + ("0" if token[-1] != "0" else "1")})
    with closing(NativeComparisonServer(*paths, library_id="b")) as other:
        with pytest.raises(ValueError, match="revision"):
            other.call("open_row_citation", {"citation": token})


def test_group_requires_entire_scoped_membership_and_unique_value(tmp_path):
    paths = files(tmp_path, duplicate_sheet=True)
    with closing(NativeComparisonServer(*paths)) as server:
        for question in [QUERY, QUERY.replace("rates.xlsx", "the file"), QUERY.replace("ID=27", "ID=27 or 28")]:
            assert "completeGroup" not in server.call("search_passages", {"query": question})
        scoped = QUERY + ' Use sheet "North".'
        packet = server.call("search_passages", {"query": scoped})
        g = packet.pop("completeGroup")
        assert g["nativeRows"] == [2, 4]
        labels = packet["rowCitations"]["rates.xlsx.sheet-1.md"]
        labels.pop("5")
        assert "completeGroup" not in server.offer(scoped, packet)
        assert "completeGroup" not in server.call("search_passages", {"query": scoped.replace("ID=27", "ID=28")})
        assert "completeGroup" not in server.call("search_passages", {"query": scoped.replace("ID=27", "ID=27.5")})


def test_individual_mode_has_the_same_certified_membership_and_source_text(tmp_path):
    paths = files(tmp_path)
    with (
        closing(NativeComparisonServer(*paths)) as grouped,
        closing(NativeComparisonServer(*paths, group_labels=False)) as only,
    ):
        a, b = (s.call("search_passages", {"query": QUERY}) for s in (grouped, only))
        token = a["completeGroup"].pop("citation")
        assert a == b
        assert token not in only.citation_aliases.issued
