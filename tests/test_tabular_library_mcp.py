import hashlib
import json
import subprocess
import sys

import pytest
from openpyxl import Workbook

from fli_demo.file_library_mcp import covered
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.native_source import import_library, load_map, locate
from fli_demo.tabular_library_mcp import TabularServer


def make_corpus(path, *, sampled=False, many=False, conflicting=False, different_postal=False):
    originals = path / "originals"
    originals.mkdir()
    for year in (2025, 2026):
        book = Workbook()
        sheet = book.active
        sheet.title = "Dispatch"
        sheet.append([f"FY{year} Atlas tariffs"])
        sheet.append(["Effective date: January 1, " + str(year)])
        postal = "Postal Code" if different_postal and year == 2026 else "ZIP"
        sheet.append(["Destination", "State", f"FY{year % 100} Lodging Rate", "Season", postal, "SKU", "FiscalYear"])
        y = year + 1 if conflicting and year == 2025 else year
        for row in [
            ["York", "ME", 51, "Spring", "00137", "B-741", y],
            ["York", "ME", 62, "Summer", "00137", "B-741", y],
            ["York", "PA", 49, "Summer", "00349", "A-349", y],
            ["New York", "NY", 82, "Any", "00422", "Q-345", y],
        ]:
            sheet.append(row)
        if many:
            for n in range(6):
                sheet.append(["York", "ME", 80 + n, "Special", "00137", "B-741", y])
        book.save(originals / f"Atlas {year}.xlsx")
    library = path / "library"
    selection = {f"Atlas {year}.xlsx": {"Dispatch": [4, 5]} for year in (2025, 2026)} if sampled else None
    import_library(originals, library, selection)
    return library / "corpus"


def ask(s, query):
    return s.call("search_passages", {"query": query})


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    return make_corpus(tmp_path_factory.mktemp("printed-rows"))


def check_ranges(c, packet):
    for s in packet["sources"]:
        body = (c / s["document"]).read_bytes()
        assert hashlib.sha256(body).hexdigest() == s["source_sha256"]
        assert "".join(body.decode().splitlines(keepends=True)[s["start_line"] - 1 : s["end_line"]]) == s["text"]
    available = covered(packet["sources"])
    for row in packet["indexedRows"]["rows"]:
        doc, span = row["rowCitation"].split(":L")
        n = int(span.split("-")[0])
        profile = load_map(c.parent, doc)
        assert locate(profile, n)[0]["range"] == row["nativeRange"]
        assert profile["sourceSHA256"] == row["originalSHA256"]
        assert profile["selection"] == row["selection"]
        assert (doc, n) in available
        for lo, hi, *_, role, _ in profile["ranges"]:
            if role in {"title", "context", "header"}:
                assert all((doc, i) in available for i in range(lo, hi + 1))


@pytest.mark.parametrize(
    ("q", "count", "names"),
    [
        ("What lodging rate is listed for York, ME in FY2025?", 2, {"Atlas 2025.xlsx"}),
        ("For York, ME what lodging rate is printed for FY2025 and FY2026?", 4, {"Atlas 2025.xlsx", "Atlas 2026.xlsx"}),
        ("Give the lodging rate for York in FY2026.", 3, {"Atlas 2026.xlsx"}),
        ("What is the lodging rate for New York?", 2, {"Atlas 2025.xlsx", "Atlas 2026.xlsx"}),
        ("Show the row for New York in Atlas 2026.xlsx.", 1, {"Atlas 2026.xlsx"}),
        ("What lodging amount is printed for York in ME in FY2026?", 2, {"Atlas 2026.xlsx"}),
        ("Plot the lodging rate for York and New York in FY2025.", 4, {"Atlas 2025.xlsx"}),
        ("What rows are present for New York in the FY2025 table?", 1, {"Atlas 2025.xlsx"}),
        (
            "What does each ZIP workbook list for 00137? Compare FY2025 and FY2026.",
            4,
            {"Atlas 2025.xlsx", "Atlas 2026.xlsx"},
        ),
        ("For 00349, what does each postal code workbook show?", 2, {"Atlas 2025.xlsx", "Atlas 2026.xlsx"}),
        ("In the field named SKU, which entry is under B-741 for fiscal year 2025?", 2, {"Atlas 2025.xlsx"}),
    ],
)
def test_all_matching_native_rows(corpus, q, count, names):
    old = IndexedServer(corpus)
    base = ask(old, q)
    control = TabularServer(corpus, "indexed")
    s = TabularServer(corpus, "tabular")
    assert ask(control, q) == base
    assert "indexedRows" not in base
    assert old.tool_list() == control.tool_list() == s.tool_list()
    result = ask(s, q)
    assert result["sources"][: len(base["sources"])] == base["sources"]
    assert not covered(base["sources"]) & covered(result["sources"][len(base["sources"]) :])
    meta = result["indexedRows"]
    assert meta["matchedRows"] == meta["includedRows"] == count
    assert {r["workbook"] for r in meta["rows"]} == names
    check_ranges(corpus, result)
    r = s.call("open_section", {"citation": meta["rows"][0]["rowCitation"]})
    assert r["sources"]


@pytest.mark.parametrize(
    "q",
    [
        "What lodging rate is listed for York, ZZ in FY2026?",
        "What lodging rate is listed for York, zz in FY2026?",
        "What lodging rate is listed for York within the state of Boston in FY2026?",
        "What lodging rate is listed for York in ZZ?",
        "What lodging rate is listed for York in Maine in FY2025?",
        "What lodging rate is listed for York, ME in FY2099?",
        "What lodging rate is listed for York, ME in FY2025 and FY2099?",
        "What lodging rate is listed for York in unknown.xlsx?",
        "What lodging rate is listed for York in Atlas 2025.xlsx and unknown.xlsx?",
        "What lodging rate is listed for North York, ME?",
        "What lodging rate is listed for York Falls in FY2025?",
        "What lodging rate is listed for York County in FY2025?",
        "Who may grant an exception for York in FY2025?",
        "Tell me about York, ME in FY2026.",
        "What is the atomic radius in York, ME in the FY2026 workbook?",
        "What was the rate for Yorkville, ME in FY2026?",
        "What does the ZIP workbook list for voucher 00137?",
        "For 00137, an invoice number, what does the ZIP workbook list?",
        "What does the ZIP workbook list for 00137 dollars?",
        "What does the ZIP workbook list for 00137 people?",
        "What does the ZIP workbook list for € 00137?",
        "What does the ZIP workbook list for an amount of 00137?",
        "What does the ZIP workbook list for 00137.62?",
        "What does the ZIP workbook list for 00137/2024?",
        "What does the ZIP workbook list for 00137-0600?",
        "What does the ZIP workbook list for an Excel date of 00137?",
        "What does the ZIP workbook list for 00137@example.org?",
        "Does the ZIP workbook contain a rate for 00137 pieces?",
        "What does the ZIP workbook list for 00137? This is not a ZIP identifier.",
        "What does the ZIP workbook list for 00137? The entry refers to 00137 dollars.",
        "What is the lodging rate for York, ME using voucher 00137 in the ZIP workbook?",
        "What does the ZIP workbook list for 00137 and 99999?",
        "What does the ZIP workbook list for 00137? Also show the row for 99999.",
        "What does the ZIP workbook list for 99999?",
        "The amount is 00137. Which ZIP workbook is this?",
        "What does the SKU column list for A-349 and B-999?",
        "What does the ZIP workbook list for 00137 for FY2026 and FY2030?",
    ],
)
def test_defer_ambiguous_unbound_unknowns(corpus, q):
    assert ask(TabularServer(corpus), q) == ask(IndexedServer(corpus), q)


def test_passthrough_existing_exact_matches_limit_and_source_map_validation(tmp_path):
    c = make_corpus(tmp_path)
    q = "What is the charge for ZIP 00137 in FY2026?"
    s = TabularServer(c, max_calls=1)
    old = IndexedServer(c)
    assert ask(s, q) == ask(old, q)
    with pytest.raises(ValueError, match="allowance"):
        ask(s, q)
    source_map = next((c.parent / "provenance").glob("*.json.gz"))
    source_map.write_bytes(source_map.read_bytes() + b"x")
    with pytest.raises(ValueError, match="Stale"):
        TabularServer(c, "tabular")
    assert TabularServer(c, "indexed").tool_list() == old.tool_list()


def test_overflow_and_conflicting_fiscal_defer(tmp_path):
    many, conflict = tmp_path / "many", tmp_path / "conflict"
    many.mkdir()
    conflict.mkdir()
    for c, q in [
        (make_corpus(many, many=True), "What lodging rate is listed for York, ME?"),
        (make_corpus(conflict, conflicting=True), "What lodging rate is listed for York, ME in FY2026?"),
    ]:
        assert ask(TabularServer(c), q) == ask(IndexedServer(c), q)


def test_sampled_native_scope_and_varying_postal_headers(tmp_path):
    c = make_corpus(tmp_path, sampled=True, different_postal=True)
    out = ask(TabularServer(c), "What does the ZIP workbook record for 00137 across all editions?")
    assert out["indexedRows"]["fields"] == ["postal code", "zip"]
    assert out["indexedRows"]["matchedRows"] == 4
    assert {r["selection"] for r in out["indexedRows"]["rows"]} == {"explicit"}
    check_ranges(c, out)


def test_complete_addition_must_fit_even_if_all_rows_are_already_visible(corpus, monkeypatch):
    from fli_demo import tabular_library_mcp

    query = "What lodging rate is listed for York, ME?"
    server = TabularServer(corpus)
    assert ask(server, query)["indexedRows"]["includedRows"] == 4
    monkeypatch.setattr(tabular_library_mcp, "MAX_ADDITION_BYTES", 100)
    assert ask(server, query) == ask(IndexedServer(corpus), query)


def test_uncertified_markdown_and_stdio(corpus, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "places.md").write_text("# Atlas tariffs\n\n| City | Cost |\n|---|---|\n| York | 44 |\n")
    assert ask(TabularServer(plain), "What cost is printed for York?") == ask(
        IndexedServer(plain), "What cost is printed for York?"
    )
    args = [
        sys.executable,
        "-m",
        "fli_demo.tabular_library_mcp",
        "--mode",
        "tabular",
        "--corpus",
        str(corpus),
        "--max-calls",
        "1",
    ]
    assert json.loads(subprocess.check_output([*args, "--list"])) == TabularServer(corpus).tool_list()
    request = [
        {"name": "search_passages", "arguments": {"query": "What lodging rate is listed for New York in FY2026?"}}
    ]
    out = json.loads(subprocess.check_output([*args, "--request", json.dumps(request)]))
    assert out["indexedRows"]["includedRows"] == 1
