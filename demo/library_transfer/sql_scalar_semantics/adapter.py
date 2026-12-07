"""Execute bounded scalar operations using an original SQLite column's actual semantics."""

import base64
import json
import math
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from demo.library_transfer.sql_table_transfer import prepare as old

AGGS = {
    "countRows": "COUNT",
    "countNonNull": "COUNT",
    "countDistinct": "COUNT",
    "sum": "SUM",
    "avg": "AVG",
    "min": "MIN",
    "max": "MAX",
}
OPS = {
    "eq": "=",
    "neq": "!=",
    "lt": "<",
    "lte": "<=",
    "gt": ">",
    "gte": ">=",
    "isNull": "IS NULL",
    "notNull": "IS NOT NULL",
}


def tagged(value):
    if isinstance(value, bytes):
        return ["blob", base64.b64encode(value).decode("ascii")]
    if isinstance(value, float) and not math.isfinite(value):
        return ["real", repr(value)]
    return value


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


@dataclass
class NativeTable:
    db: object
    path: Path
    revision: str
    table: str
    columns: list
    references: dict

    @classmethod
    def open(cls, path, table, expected=None):
        path = Path(path)
        revision = old.study.filehash(path)
        if expected is not None and revision != expected:
            raise ValueError("Source revision has changed")
        db = old.connect(path)
        try:
            actual = db.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name=? COLLATE NOCASE", (table,)
            ).fetchone()
            if not actual:
                raise ValueError("Unknown source table")
            name = actual[0]
            cols = [r[1] for r in db.execute(f"PRAGMA table_info({old.quote(name)})")]
            if not cols or "rowid" in [c.casefold() for c in cols]:
                raise ValueError("No unambiguous original row identifier")
            db.execute(f"SELECT rowid FROM {old.quote(name)} LIMIT 1").fetchall()
            refs = {r[3].casefold(): (r[2], r[4]) for r in db.execute(f"PRAGMA foreign_key_list({old.quote(name)})")}
            return cls(db, path, revision, name, cols, refs)
        except Exception:
            db.close()
            raise

    def close(self):
        self.db.close()

    def column(self, c):
        if type(c) is not int or not 0 <= c < len(self.columns):
            raise ValueError("Column is not in the source")
        return old.quote(self.columns[c])

    def clauses(self, filters):
        if not isinstance(filters, list) or len(filters) > 24:
            raise ValueError("Unsupported predicate list")
        phrases = []
        args = []
        used = []
        for f in filters:
            if not isinstance(f, dict) or f.get("operator") not in OPS or set(f) - {"column", "operator", "value"}:
                raise ValueError("Invalid source predicate")
            col = self.column(f.get("column"))
            op = f["operator"]
            used.append(f["column"])
            if op in {"isNull", "notNull"}:
                if f.get("value") is not None:
                    raise ValueError("NULL test takes no literal")
                phrases.append(col + " " + OPS[op])
                continue
            if "value" not in f or type(f["value"]) not in (str, int, float, type(None)):
                raise ValueError("A literal scalar is required")
            literal = f["value"]
            if isinstance(literal, str) and len(literal) > 4096:
                raise ValueError("Literal exceeds the read budget")
            if isinstance(literal, float) and not math.isfinite(literal):
                raise ValueError("Nonfinite input")
            phrases.append(col + " " + OPS[op] + " ?")
            args.append(literal)
        return " AND ".join(phrases) or "1", args, used

    def query(self, plan):
        if not isinstance(plan, dict) or set(plan) - {"op", "column", "filters"} or plan.get("op") not in AGGS:
            raise ValueError("Unsupported scalar expression")
        op = plan["op"]
        predicate, args, used = self.clauses(plan.get("filters", []))
        if op == "countRows":
            if "column" in plan:
                raise ValueError("Row counts have no operand column")
            operand = "*"
        else:
            c = plan.get("column")
            operand = self.column(c)
            used.append(c)
            if op == "countDistinct":
                operand = "DISTINCT " + operand
        sql = f"SELECT {AGGS[op]}({operand}) FROM {old.quote(self.table)} WHERE {predicate}"
        return sql, predicate, args, sorted(set(used))

    def read_rows(self, plan, offset=0, limit=None):
        if (
            type(offset) is not int
            or offset < 0
            or (limit is not None and (type(limit) is not int or not 1 <= limit <= 256))
        ):
            raise ValueError("Invalid bounded receipt page")
        _, predicate, args, used = self.query(plan)
        fields = ", ".join(self.column(i) for i in used)
        query = f"SELECT rowid, ({predicate}), " + fields if fields else f"SELECT rowid, ({predicate})"
        query += f" FROM {old.quote(self.table)} ORDER BY rowid"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            args = [*args, limit, offset]
        return self.db.execute(query, args)

    def scalar(self, plan):
        sql, _, args, _ = self.query(plan)
        return self.db.execute(sql, args).fetchone()[0]

    def calculate(self, plan):
        sql, _, args, used = self.query(plan)
        value = self.db.execute(sql, args).fetchone()[0]
        digest = sha256()
        n = matched = unknown = 0
        for row in self.read_rows(plan):
            raw = [tagged(v) for v in row]
            digest.update((compact(raw) + "\n").encode())
            n += 1
            matched += row[1] == 1
            unknown += row[1] is None
        proof = dict(
            revision=self.revision,
            table=self.table,
            expression=plan,
            columns=[self.columns[i] for i in used],
            rows=n,
            matchedRows=matched,
            unknownRows=unknown,
            predicateRowsSHA=digest.hexdigest(),
            answer=tagged(value),
        )
        proof["receiptSHA"] = sha256(compact(proof).encode()).hexdigest()
        return proof

    def reopen(self, receipt, offset=0, limit=25):
        if self.revision != receipt.get("revision") or old.study.filehash(self.path) != self.revision:
            raise ValueError("Source revision has changed")
        if receipt.get("table") != self.table or sha256(
            compact({k: v for k, v in receipt.items() if k != "receiptSHA"}).encode()
        ).hexdigest() != receipt.get("receiptSHA"):
            raise ValueError("Unknown original-table receipt")
        rows = [[tagged(v) for v in row] for row in self.read_rows(receipt["expression"], offset, limit)]
        return dict(
            revision=self.revision,
            table=self.table,
            columns=receipt["columns"],
            rows=rows,
            offset=offset,
            nextOffset=offset + len(rows) if offset + len(rows) < receipt["rows"] else None,
        )
