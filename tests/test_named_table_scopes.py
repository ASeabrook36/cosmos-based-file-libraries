from pathlib import Path

import pytest

from fli_demo.named_table_scopes import NamedTableScopes
from fli_demo.tabular_library_mcp import TabularServer

LIBRARY = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/native-travel/corpus"


def test_unique_native_filename_and_snapshot_select_the_same_scoped_result_as_its_revision_handle():
    backend = TabularServer(LIBRARY)
    server = NamedTableScopes(backend)
    args = {"field": "zip", "value": "01840", "fiscal_year": 2026}
    (ref,) = server.aliases["zip26.xlsx"]
    expected = backend.call("lookup_rows", {**args, "table": ref})
    assert expected["match"]["matchedRows"] > 0
    for scope in (ref, "ZIP26.XLSX", "zip26.xlsx.md", "zip26.xlsx#Zip Code"):
        actual = server.call("lookup_rows", {**args, "table": scope})
        assert actual == expected
    assert server.call("lookup_rows", args) == backend.call("lookup_rows", args)


def test_ambiguous_absent_and_stale_scopes_do_not_drop_source_constraints_or_consume_a_successful_call():
    backend = TabularServer(LIBRARY, max_calls=1)
    server = NamedTableScopes(backend)
    args = {"field": "zip", "value": "01840", "fiscal_year": 2026}
    for scope, issue in (("Sheet1", "Ambiguous"), ("ZIP", "Unknown"), ("fake.md@old#x:table:1", "stale")):
        with pytest.raises(ValueError, match=issue):
            server.call("lookup_rows", {**args, "table": scope})
    assert server.call("lookup_rows", {**args, "table": "zip26.xlsx"})["match"]["matchedRows"] > 0
    with pytest.raises(ValueError, match="allowance"):
        server.call("lookup_rows", args)


def test_lookup_help_is_bounded_and_does_not_modify_the_frozen_backend_schema():
    backend = TabularServer(LIBRARY)
    server = NamedTableScopes(backend)
    assert "description" not in backend.tools["lookup_rows"][1]["table"]
    assert len(server.tools["lookup_rows"][1]["table"]["description"]) < 300
    q = {"query": "What meals amount is listed under ZIP 01840 in FY2026?"}
    assert server.call("search_passages", q) == backend.call("search_passages", q)
