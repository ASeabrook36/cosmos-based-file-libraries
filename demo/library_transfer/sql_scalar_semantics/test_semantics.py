import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from demo.library_transfer.sql_scalar_semantics import adapter, grain, service


class ScalarSemantics(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "matches.sqlite"
        with sqlite3.connect(self.path) as cx:
            cx.executescript(
                "CREATE TABLE matches (WinnerID INTEGER, Code TEXT, Team TEXT COLLATE NOCASE, "
                "Padded TEXT COLLATE RTRIM, Score REAL);"
            )
            cx.executemany(
                "INSERT INTO matches VALUES (?,?,?,?,?)",
                [
                    (7, " APG", "A", "yes ", None),
                    (7, "APG", "a", "yes", 5),
                    (9, "", "B", "yes", 7),
                    (None, None, None, "no", None),
                ],
            )
        self.table = adapter.NativeTable.open(self.path, "matches")
        self.addCleanup(self.table.close)

    def test_original_comparisons(self):
        def one(c, op, v):
            return self.table.calculate({"op": "countRows", "filters": [{"column": c, "operator": op, "value": v}]})

        self.assertEqual(one(1, "eq", "APG")["answer"], 1)
        self.assertEqual(one(1, "eq", " APG")["answer"], 1)
        self.assertEqual(one(2, "eq", "a")["answer"], 2)
        self.assertEqual(one(3, "eq", "yes")["answer"], 3)
        proof = one(4, "gte", 5)
        self.assertEqual((proof["answer"], proof["unknownRows"]), (2, 2))
        self.assertEqual(one(4, "isNull", None)["answer"], 2)
        self.assertEqual(one(1, "neq", "APG")["answer"], 2)

    def test_distinct_null_and_nullable_aggregate(self):
        count = lambda c, op: self.table.scalar({"op": op, "column": c, "filters": []})
        self.assertEqual(count(0, "countNonNull"), 3)
        self.assertEqual(count(0, "countDistinct"), 2)
        self.assertEqual(count(1, "countDistinct"), 3)
        self.assertEqual(count(2, "countDistinct"), 2)
        self.assertIsNone(
            self.table.scalar({"op": "avg", "column": 4, "filters": [{"column": 4, "operator": "isNull"}]})
        )

    def test_two_meanings_are_visible(self):
        both = grain.describe(self.table, "How many winners participated?", [])
        self.assertEqual(both["status"], "two labelled counts")
        self.assertEqual((both["originalRows"], both["distinctValue"], both["value"]), (4, 2, None))
        self.assertEqual(grain.describe(self.table, "How many distinct winners participated?", [])["value"], 2)

    def test_receipt_reopens_and_original_edit_expires(self):
        app = service.ScalarServer(self.table)
        r = app.call("calculate_scalar", {"expression": {"op": "countDistinct", "column": 2}})
        with closing(adapter.NativeTable.open(self.path, "matches")) as t:
            new = service.ScalarServer(t)
            packet = new.call("open_scalar_receipt", {"receipt": r["receipt"], "limit": 2})
            self.assertEqual(packet["rows"], [[1, 1, "A"], [2, 1, "a"]])
            self.assertEqual(packet["nextOffset"], 2)
            bad = dict(r["receipt"], expression={"op": "countRows"})
            with self.assertRaises(ValueError):
                new.call("open_scalar_receipt", {"receipt": bad})
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO matches VALUES (NULL,NULL,NULL,NULL,NULL)")
        with self.assertRaises(ValueError):
            app.call("open_scalar_receipt", {"receipt": r["receipt"]})

    def test_rejects_malformed_and_overlong_arguments(self):
        app = service.ScalarServer(self.table)
        for bad in (
            [],
            {"op": "countRows", "column": 2},
            {"op": "countRows", "filters": "x"},
            {"op": "min", "column": 99},
            {"op": "countRows", "filters": [{"column": 1, "operator": "eq", "value": "x" * 5000}]},
        ):
            with self.subTest(bad=type(bad)), self.assertRaises(ValueError):
                app.call("calculate_scalar", {"expression": bad})
