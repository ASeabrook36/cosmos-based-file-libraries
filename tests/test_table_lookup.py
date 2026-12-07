import pytest

from fli_demo.table_lookup_mcp import FamilyLibrary, FamilyServer


def write(p, lines):
    p.write_text("\n".join(lines) + "\n")


@pytest.fixture
def sheets(tmp_path):
    for year in (2027, 2028):
        write(
            tmp_path / f"edition-{year}.md",
            [
                f"# Winter manifest FY{year}",
                "",
                "| Parcel code | Station | Window | Counts |",
                "| --- | --- | --- | --- |",
                "| 00724 | Oak | Earlier | 6 |",
                "| 00724 | Elm | Later | 8 |",
                "| 724 | Oak | Earlier | 5 |",
                *(f"| A-27 | Station {n} | Noon | {n} |" for n in range(13)),
            ],
        )
    write(
        tmp_path / "undated.md",
        ["# Undated manifest", "", "| Parcel code | Station | Counts |", "| --- | --- | --- |", "| 01000 | Spur | 3 |"],
    )
    return tmp_path


def test_exact_key_returns_competing_rows_only_and_labels_native_fields(sheets):
    lib = FamilyLibrary(sheets, "family")
    r = lib.lookup("Parcel code", "00724", fiscal_year=2028)
    assert r["match"]["complete"] and r["match"]["matchedRows"] == 2
    assert "edition-2028.md" in r["match"]["rows"][0]["rowCitation"]
    bound = lib.keys.bound_values(r)
    assert [[(c["label"], c["value"]) for c in b["cells"]][-1] for b in bound] == [("Counts", "6"), ("Counts", "8")]
    assert all(line["document"] == "edition-2028.md" for line in r["sources"])
    assert lib.natural("What are the entries for parcel code 00724 in FY2028?")["match"]["matchedRows"] == 2


def test_unknown_scope_missing_keys_and_cross_edition(sheets):
    lib = FamilyLibrary(sheets, "family")
    assert lib.lookup("Parcel code", "00724")["match"]["matchedRows"] == 4
    assert not lib.lookup("Parcel code", "01000", fiscal_year=2027)["match"]["complete"]
    assert lib.lookup("Parcel code", "01000", fiscal_year=2027)["match"]["matchesWithoutVerifiedFiscalYear"] == 1
    assert lib.lookup("Parcel code", "none")["match"]["matchedRows"] == 0
    with pytest.raises(ValueError, match="Unknown indexed"):
        lib.lookup("Fee", "00724")
    assert not lib.keys.key_in_query("Which items cost $00724?")
    assert not lib.keys.key_in_query("Compare 00724 with 01000")


def test_paged_matches_require_same_query_and_revision(sheets):
    lib = FamilyLibrary(sheets, "family")
    first = lib.lookup("Parcel code", "A-27", fiscal_year=2027)["match"]
    assert first["matchedRows"] == 13 and not first["complete"] and first["nextOffset"] == 8
    other = lib.lookup("Parcel code", "A-27", fiscal_year=2027, offset=8, expected_result=first["resultId"])["match"]
    assert len(other["rows"]) == 5 and other["nextOffset"] is None
    with pytest.raises(ValueError, match="original matched"):
        lib.lookup("Parcel code", "A-27", fiscal_year=2028, offset=8, expected_result=first["resultId"])
    path = sheets / "edition-2027.md"
    path.write_text(path.read_text().replace("Noon", "Morning"))
    new = FamilyLibrary(sheets, "family")
    with pytest.raises(ValueError, match="original matched"):
        new.lookup("Parcel code", "A-27", fiscal_year=2027, offset=8, expected_result=first["resultId"])


def test_typed_lookup_and_ordinary_search_share_originals(sheets):
    lib = FamilyLibrary(sheets, "family")
    srv = FamilyServer(lib, True)
    r = srv.call("lookup_rows", {"field": "Parcel code", "value": "00724", "fiscal_year": 2027})
    s = srv.call("search_passages", {"query": "What is the count for parcel code 00724 in FY2027?"})
    assert r["sources"] == s["sources"]
    assert len(srv.tool_list()) == 2 and len(FamilyServer(lib, False).tool_list()) == 1
    for raw in (
        {},
        {"field": [], "value": 5},
        {"field": "Parcel code", "value": "00724", "table": []},
        {"field": "Parcel code", "value": "00724", "offset": True},
    ):
        with pytest.raises(ValueError):
            srv.call("lookup_rows", raw)
