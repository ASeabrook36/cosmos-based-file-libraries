import hashlib
import json
import subprocess
import sys

import pytest
from openpyxl import Workbook

from fli_demo.file_library_mcp import FileLibraryServer, covered
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.native_source import import_library
from fli_demo.worksheet_grid import project


def ask(s, q):
    return s.call("search_passages", {"query": q})


def flat(tmp, years=(2023, 2024, 2025, 2026, 2027, 2028), repeats=1, width=0):
    corpus = tmp / "corpus"
    corpus.mkdir()
    for year in years:
        rows = [
            "# Atlas tariffs",
            "",
            "| ZIP | FiscalYear | October |",
            "|---|---|---|",
            *[f"| 00137 | {year} | {i + 50}{'x' * width} |" for i in range(repeats)],
            f"| 00349 | {year} | 137 |",
        ]
        (corpus / f"edition{year}.md").write_text("\n".join(rows) + "\n")
    return corpus


def verify_sources(corpus, packet):
    for s in packet["sources"]:
        raw = (corpus / s["document"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == s["source_sha256"]
        lines = raw.decode().splitlines(keepends=True)
        assert "".join(lines[s["start_line"] - 1 : s["end_line"]]) == s["text"]


def test_adds_all_six_competing_editions_preserves_search_and_tools(tmp_path):
    corpus = flat(tmp_path)
    indexed, plain, legacy = (
        IndexedServer(corpus),
        IndexedServer(corpus, "passages"),
        FileLibraryServer(corpus, "library"),
    )
    old = IndexedServer(corpus, "library")
    assert legacy.tool_list() == old.tool_list() == indexed.tool_list()
    q = "What is the October amount for ZIP 00137?"
    base = ask(legacy, q)
    assert ask(old, q) == base
    literal = ask(plain, q)
    assert [t["name"] for t in plain.tool_list()] == ["search_passages"]
    assert literal == plain.library.search(q)
    out = ask(indexed, q)
    assert out["sources"][: len(base["sources"])] == base["sources"]
    assert covered(base["sources"]).isdisjoint(covered(out["sources"][len(base["sources"]) :]))
    assert out["indexedRows"]["includedRows"] == 6
    assert len({s["document"] for s in base["sources"]}) <= 3
    assert {r["rowCitation"].split(":")[0] for r in out["indexedRows"]["rows"]} == {
        f"edition{y}.md" for y in range(2023, 2029)
    }
    verify_sources(corpus, out)
    for query, years in [
        ("Compare ZIP code 00137 in FY2024 and FY2026", [2024, 2026]),
        ("Which amount for postal code 00137 fiscal year 2025?", [2025]),
        ("Look up 00137 ZIP in FY2027", [2027]),
    ]:
        chosen = ask(indexed, query)["indexedRows"]
        assert chosen["fiscalYears"] == years
        assert {r["rowCitation"].split(":")[0] for r in chosen["rows"]} == {f"edition{y}.md" for y in years}
    appended = out["sources"][len(base["sources"]) :][0]
    opened = indexed.call("open_section", {"citation": appended["citation"]})
    assert opened["sources"][0]["document"] == appended["document"]


@pytest.mark.parametrize(
    "q",
    [
        "What does the Atlas tariff say about $00137?",
        "A price of $00137 appears in the postal book",
        "Is ZIP $00137 the price?",
        "What happens when the ZIP is not present and the price is 00137?",
        "Which ZIP applies to a charge of 00137?",
        "Does the $ 00137 ZIP surcharge apply?",
        "For ZIP 99999 is the October limit 00137?",
        "Which ZIP 00137 and 00349 apply?",
        "For ZIP 00137 in FY2099 what is the value?",
    ],
)
def test_unbound_price_unknown_or_multiple_keys_are_unchanged(tmp_path, q):
    c = flat(tmp_path, (2026,))
    assert ask(IndexedServer(c), q) == ask(IndexedServer(c, "library"), q)


def test_too_many_matches_and_large_evidence_have_actionable_fallback(tmp_path):
    small = tmp_path / "many"
    small.mkdir()
    c = flat(small, (2027,), repeats=13)
    s = IndexedServer(c, max_calls=2)
    query = "What about ZIP 00137?"
    out = ask(s, query)
    info = out["indexedRows"]
    assert info["matchedRows"] == 13 and info["includedRows"] == 0
    assert out["sources"] == ask(IndexedServer(c, "library"), query)["sources"]
    assert s.call(info["readMore"]["name"], info["readMore"]["arguments"])["match"]["matchedRows"] == 13
    with pytest.raises(ValueError, match="allowance"):
        ask(s, query)
    large = tmp_path / "large"
    large.mkdir()
    c = flat(large, (2024, 2025, 2026, 2027, 2028, 2029), width=5500)
    out = ask(IndexedServer(c), query)
    assert out["indexedRows"]["matchedRows"] == 6 and out["indexedRows"]["includedRows"] == 0
    assert out["indexedRows"]["readMore"]["name"] == "lookup_rows"


def grid(tmp):
    c, p = tmp / "corpus", tmp / "provenance"
    c.mkdir()
    p.mkdir()
    for year in (2025, 2026):
        wb = Workbook()
        ws = wb.active
        ws.title = "Measured harvest"
        ws.append(["row headers in column A and column headers in rows 3 through 4"])
        ws.append(["Orchard inventory"])
        ws.append(["Branch", "Prior", None, "Current"])
        ws.append([None, "Crates", "Mass", "Crates", "Mass"])
        for name in ("York", "New York", "River"):
            ws.append([name, year - 2020, 6, 8, 18])
        ws.append([f"Release Date: January {year}"])
        for span in ["A1:E1", "A2:E2", "A3:A4", "B3:C3", "D3:E3", "A8:E8"]:
            ws.merge_cells(span)
        path = tmp / f"orchard-{year}.xlsx"
        wb.save(path)
        text, meta = project(path)
        (c / (path.name + ".md")).write_text(text)
        (p / (path.name + ".md.grid.json")).write_text(json.dumps(meta))
    (c / "policy.md").write_text("# New York procedures\n\nThe orchard workers board determines exceptions.\n")
    return c


def test_worksheet_row_gates_nested_labels_competing_sheets_and_unknown_workbook(tmp_path):
    c = grid(tmp_path)
    base = IndexedServer(c, "library")
    s = IndexedServer(c)
    for q in [
        "Who may grant exceptions in New York?",
        "What orchard policy exception may the board grant for New York?",
        "Does the policy permit a trip to York?",
        "What branch is closed in Borland?",
        "For New York in something-else.xlsx give the crates",
    ]:
        assert ask(s, q) == ask(base, q)
    for q, expected in [
        ("Orchard inventory crates for New York", 2),
        ("Mass for New York in orchard-2025.xlsx", 1),
        ("Compare crates for York and New York.", 4),
    ]:
        out = ask(s, q)
        assert out["sources"][: len(ask(base, q)["sources"])] == ask(base, q)["sources"]
        info = out["indexedRows"]
        assert info["matchedRows"] == info["includedRows"] == expected
        assert all("D3:E3" in g["columnPaths"]["D"] for g in info["worksheets"].values())
        for name in info["worksheets"]:
            assert {(name, n) for n in (2, 3, 4, 6, 8)} <= covered(out["sources"])
        if "orchard-2025.xlsx" in q:
            assert set(info["worksheets"]) == {"orchard-2025.xlsx.md"}
        verify_sources(c, out)


def test_native_xlsx_role_rows_identity_and_stale_map_rejected_repeatedly(tmp_path):
    org = tmp_path / "originals"
    org.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.append(["Dispatch charges"])
    ws.merge_cells("A1:C1")
    ws.append(["Effective date: January 1, 2026"])
    ws.append(["ZIP", "FiscalYear", "Cost"])
    ws.append(["00137", 2026, 14])
    wb.save(org / "dispatch.xlsx")
    native = tmp_path / "native"
    import_library(org, native, None)
    c = native / "corpus"
    q = "What is the cost for ZIP 00137?"
    out = ask(IndexedServer(c), q)
    assert out["indexedRows"]["includedRows"] == 1
    text = "".join(s["text"] for s in out["sources"])
    assert "Dispatch charges" in text and "Effective date" in text and "FiscalYear" in text
    verify_sources(c, out)
    path = native / "provenance/dispatch.xlsx.md.json.gz"
    path.write_bytes(path.read_bytes() + b"x")
    bad = IndexedServer(c)
    for _ in range(2):
        with pytest.raises(ValueError, match="Stale"):
            ask(bad, q)


def test_cli_list_and_request(tmp_path):
    c = flat(tmp_path, (2024,))
    args = [
        sys.executable,
        "-m",
        "fli_demo.indexed_library_mcp",
        "--corpus",
        str(c),
        "--mode",
        "indexed",
        "--max-calls",
        "1",
    ]
    listed = json.loads(subprocess.check_output([*args, "--list"]))
    assert "lookup_rows" in {x["name"] for x in listed}
    out = json.loads(
        subprocess.check_output(
            [*args, "--request", json.dumps([{"name": "search_passages", "arguments": {"query": "ZIP 00137 FY2024"}}])]
        )
    )
    assert out["indexedRows"]["includedRows"] == 1
