import json
import sqlite3
from contextlib import closing

import pytest

from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.row_selection.adapter import execute, render_result, reopen


@pytest.fixture
def database():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE sample(name TEXT COLLATE NOCASE, score INTEGER, tag TEXT, other BLOB)")
        db.executemany(
            "INSERT INTO sample VALUES(?,?,?,?)",
            [
                ("Alpha", 10, "rate%_1", b"abc"),
                ("alpha", 14, "RATE%_1", b"def"),
                ("Beta", 14, None, b"x"),
                ("Delta", 4, "rate12", None),
                (None, 20, "misc", b""),
                ("omega", None, "none", None),
            ],
        )
        yield db


def test_combines_filters_or_group_and_native_order(database):
    plan = {
        "select": [0, 1],
        "filters": [{"column": 1, "operator": "gte", "value": "10"}],
        "anyFilters": [{"column": 0, "operator": "eq", "value": "aLpHa"}, {"column": 2, "operator": "isNull"}],
        "order": [{"column": 1, "descending": True}, {"column": 0, "descending": False}],
    }
    result = execute(database, "sample", plan)
    expected = database.execute(
        "SELECT name,score FROM sample WHERE score>=? AND (name=? OR tag IS NULL) ORDER BY score DESC,name,rowid",
        ("10", "aLpHa"),
    ).fetchall()
    assert result["value"] == [list(row) for row in expected]
    assert result["receipt"]["columns"] == [[0, "name"], [1, "score"], [2, "tag"]]
    assert result["receipt"]["matched"] == result["receipt"]["candidates"] == 3


def test_distinct_preserves_native_collation_nulls_and_source_proof(database):
    result = execute(database, "sample", {"select": [0], "distinct": True, "order": [{"column": 0}]})
    expected = database.execute("SELECT DISTINCT name FROM sample ORDER BY name").fetchall()
    assert result["value"] == [list(row) for row in expected]
    proof = result["receipt"]
    assert proof["matched"] == 6 and proof["candidates"] == 5
    reopened = reopen(database, "sample", proof)
    assert [row[0] for row in reopened["value"]] == list(range(1, 7))
    assert [row[1] for row in reopened["value"]][:2] == [["Alpha"], ["alpha"]]


def test_distinct_projection_with_unprojected_order_has_explicit_representative(database):
    result = execute(
        database, "sample", {"select": [0], "distinct": True, "order": [{"column": 1, "descending": True}], "limit": 3}
    )
    assert result["value"] == [[None], ["alpha"], ["Beta"]]
    assert result["receipt"]["ordering"]["distinctRepresentative"].startswith("first original")


def test_unrequested_or_tied_order_does_not_conceal_an_arbitrary_cut(database):
    unordered = execute(database, "sample", {"select": [0], "limit": 1})
    assert unordered["value"] == [["Alpha"]]
    assert unordered["receipt"]["ordering"] == {
        "specified": False,
        "deterministic": True,
        "hasTies": None,
        "limitBoundaryTie": True,
    }
    ordered = execute(database, "sample", {"select": [0], "order": [{"column": 1, "descending": True}], "limit": 2})
    assert ordered["value"] == [[None], ["alpha"]]
    assert ordered["receipt"]["ordering"]["limitBoundaryTie"]
    assert ordered["receipt"]["ordering"]["hasTies"]
    tied_inside = execute(database, "sample", {"select": [0], "order": [{"column": 1, "descending": True}], "limit": 3})
    assert tied_inside["receipt"]["ordering"]["hasTies"] and not tied_inside["receipt"]["ordering"]["limitBoundaryTie"]


def test_literal_contains_and_empty_or_group(database):
    plan = {"select": [0], "filters": [{"column": 2, "operator": "contains", "value": "rate%_"}], "anyFilters": []}
    result = execute(database, "sample", plan)
    assert result["value"] == [["Alpha"]]
    assert execute(database, "sample", {"select": [0], "filters": [{"column": 2, "operator": "eq", "value": None}]})[
        "value"
    ] == [["Beta"]]
    assert (
        execute(database, "sample", {"select": [0], "filters": [{"column": 2, "operator": "notNull"}]})["receipt"][
            "matched"
        ]
        == 5
    )


def test_caps_never_silently_clip_the_result_or_explicit_limit(database):
    assert not execute(database, "sample", {"select": [0]}, row_cap=2)["supported"]
    assert not execute(database, "sample", {"select": [0], "limit": 3}, row_cap=2)["supported"]
    r = execute(database, "sample", {"select": [0], "limit": 2}, row_cap=2)
    assert len(r["value"]) == 2 and r["receipt"]["limited"]
    assert not execute(database, "sample", {"select": [0], "limit": 2}, token_cap=12)["supported"]
    stripped = json.loads(render_result(r))
    stripped["receipt"]["examples"] = []
    fit = execute(database, "sample", {"select": [0], "limit": 2}, token_cap=tokens(render_result(stripped)))
    assert fit["value"] == r["value"] and fit["receipt"]["examples"] == []
    assert execute(database, "sample", {"select": [0], "limit": 0})["value"] == []


def test_restart_reopens_every_projected_filtered_sorted_value_and_detects_change(tmp_path):
    f = tmp_path / "example.sqlite"
    with closing(sqlite3.connect(f)) as db:
        db.execute("CREATE TABLE readings(n INTEGER, id TEXT, flags BLOB)")
        db.executemany(
            "INSERT INTO readings VALUES(?,?,?)", [(1, "north", b"\x00"), (2, "south", b"\xff"), (3, "east", b"")]
        )
        db.commit()
        plan = {
            "select": [1],
            "filters": [{"column": 0, "operator": "gt", "value": 0}],
            "order": [{"column": 2}],
            "limit": 1,
        }
        original = execute(db, "readings", plan)
        receipt = json.loads(render_result(original["receipt"]))
    with closing(sqlite3.connect(f)) as db:
        db.row_factory = sqlite3.Row
        first = reopen(db, "readings", receipt, limit=2)
        assert first["value"] == [
            [1, [1, "north", {"sqliteBlobHex": "00"}]],
            [2, [2, "south", {"sqliteBlobHex": "ff"}]],
        ]
        assert first["receipt"]["nextOffset"] == 2
        last = reopen(db, "readings", receipt, offset=2)
        assert last["receipt"]["nextOffset"] is None
        assert last["value"] == [[3, [3, "east", {"sqliteBlobHex": ""}]]]
        db.execute("UPDATE readings SET id='revised' WHERE n=2")
        assert not reopen(db, "readings", receipt)["supported"]


def test_without_rowid_primary_key_and_native_dynamic_type(database):
    database.execute(
        "CREATE TABLE composite(code TEXT COLLATE RTRIM,line INTEGER,payload, PRIMARY KEY(code,line)) WITHOUT ROWID"
    )
    database.executemany("INSERT INTO composite VALUES(?,?,?)", [("X ", 2, 10), ("X ", 1, 10.0), ("Y", 1, "10")])
    r = execute(database, "composite", {"select": [2], "distinct": True, "order": [{"column": 2}]})
    assert r["value"] == [[10.0], ["10"]]
    assert r["receipt"]["key"] == {"kind": "primary", "columns": ["code", "line"]}
    replay = reopen(database, "composite", r["receipt"])
    assert replay["value"][0] == [["X ", 1], [10.0]]


def test_quoted_originals_and_shadowed_rowid_names(database):
    database.execute('CREATE TABLE "Sales ""West"""("sort key" TEXT, rowid TEXT)')
    database.execute('INSERT INTO "Sales ""West""" VALUES (?,?)', ("same", "source"))
    r = execute(database, 'Sales "West"', {"select": [0, 1]})
    assert r["value"] == [["same", "source"]] and r["receipt"]["key"]["name"] == "_rowid_"
    database.execute("CREATE TABLE shadow(rowid,oid,_rowid_)")
    assert not execute(database, "shadow", {"select": [0]})["supported"]
    database.execute("CREATE VIEW report_view AS SELECT * FROM sample")
    assert not execute(database, "report_view", {"select": [0]})["supported"]


@pytest.mark.parametrize(
    "plan",
    [
        {"select": []},
        {"select": [False]},
        {"select": ["count(*)"]},
        {"select": [98]},
        {"select": [0], "join": []},
        {"select": [0], "order": [{"column": 1, "descending": 1}]},
        {"select": [0], "limit": True},
        {"select": [0], "filters": [{"column": 0, "operator": "contains", "value": None}]},
        {"select": [0], "filters": [{"column": 1, "operator": "<", "value": None}]},
        {"select": [0], "filters": [{"column": 1, "operator": "eq", "value": float("nan")}]},
        {"select": [0], "filters": [{"column": 1, "operator": "eq", "value": 2**70}]},
        {"select": [0], "filters": [{"column": 2, "operator": "contains", "value": "x" * 4097}]},
    ],
)
def test_invalid_plan_returns_explicit_refusal(database, plan):
    r = execute(database, "sample", plan)
    assert not r["supported"] and r["value"] is None and r["receipt"] is None and r["reason"]


def test_preserves_outer_transaction_and_refuses_invalid_source_handle(database):
    assert database.in_transaction
    r = execute(database, "sample", {"select": [0]})
    assert database.in_transaction
    assert not reopen(database, "sample", dict(r["receipt"], sha256="é" * 64))["supported"]
    assert not reopen(database, "sample", dict(r["receipt"], table="another"))["supported"]
    database.rollback()
    assert execute(database, "sample", {"select": [0]})["value"] == []


def test_refuses_generated_fields_without_evaluating_user_functions(database):
    calls = []
    database.create_function("record_call", 1, lambda x: calls.append(x) or x, deterministic=True)
    database.execute("CREATE TABLE generated(input, g GENERATED ALWAYS AS (record_call(input)) VIRTUAL)")
    database.execute("INSERT INTO generated(input) VALUES ('original')")
    calls.clear()
    assert not execute(database, "generated", {"select": [1]})["supported"]
    assert execute(database, "generated", {"select": [0]})["value"] == [["original"]]
    assert not calls
