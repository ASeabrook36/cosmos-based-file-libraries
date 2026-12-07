import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from demo.library_transfer.bird_table_transfer import run as bird
from demo.library_transfer.sql_table_transfer import prepare, replay


class PublishedTableReplay(unittest.TestCase):
    def test_original_sqlite_values_and_row_addresses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "grid.sqlite"
            with sqlite3.connect(path) as cx:
                cx.execute('CREATE TABLE "cost grid" (city TEXT, amount NUMERIC)')
                cx.executemany(
                    'INSERT INTO "cost grid"(rowid, city, amount) VALUES (?, ?, ?)',
                    [(19, "A\nB", 10), (155, " A", None), (208, "", 20)],
                )
            grid, rowids = prepare.source(path, "cost grid", ["city", "amount"])
            self.assertEqual(rowids, [19, 155, 208])
            values = [json.loads(grid.literal[slice(*grid.spans[r, 0])]) for r in range(1, 4)]
            self.assertEqual(values, ["A\nB", " A", ""])
            self.assertIsNone(json.loads(grid.literal[slice(*grid.spans[2, 1])]))
            span = grid.spans[1, 0]
            self.assertEqual(replay.visible(grid, [span]), {(1, 0)})
            self.assertEqual(replay.visible(grid, [(span[0], span[1] - 1)]), set())
            cx = prepare.connect(path)
            with self.assertRaises(sqlite3.OperationalError):
                cx.execute('UPDATE "cost grid" SET amount = 0')
            cx.close()

    def test_bird_supported_literals_and_original_alias(self):
        text = 'SELECT COUNT(DISTINCT c."city") FROM "cost grid" AS c WHERE c."amount" >= 10 AND c.city != \'It\'\'s a city\';'
        name, plan = bird.shape(text)
        self.assertEqual(name, "cost grid")
        obj = bird.resolve(plan, [(0, "city", "TEXT"), (1, "amount", "NUMERIC")])
        self.assertEqual(obj["op"], "countDistinct")
        self.assertEqual(obj["filters"][0]["column"], 1)
        self.assertEqual(obj["filters"][1]["value"], "It's a city")

    def test_rejects_queries_outside_supported_semantics(self):
        for statement in (
            "SELECT COUNT(value) FROM orders",
            "SELECT MAX(total) FROM sales WHERE total = 1 OR total = 2",
            "SELECT COUNT(*) FROM sales GROUP BY clerk",
            "SELECT COUNT(*) FROM books JOIN people",
            "SELECT AVG(other.score) FROM ratings AS r",
        ):
            with self.subTest(statement=statement), self.assertRaises(prepare.Skip):
                bird.shape(statement)


if __name__ == "__main__":
    unittest.main()
