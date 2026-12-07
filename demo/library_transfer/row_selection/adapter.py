"""Bounded original-row SELECT and stateless proof replay for a trusted, open SQLite database.

Column indices are SQLite column IDs. Values are always row arrays. Native SQLite
applies affinity, collation, ordering and DISTINCT. Literal contains uses instr,
which is case-sensitive and treats percent and underscore literally.
"""

import hashlib
import hmac
import json
import math
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_table_transfer.prepare import quote

MAX_ROWS = 1024
MAX_TOKENS = 65536
MAX_INT = 2**63 - 1
OPS = {
    "eq": "=",
    "=": "=",
    "==": "=",
    "ne": "!=",
    "neq": "!=",
    "!=": "!=",
    "<>": "!=",
    "lt": "<",
    "<": "<",
    "lte": "<=",
    "le": "<=",
    "<=": "<=",
    "gt": ">",
    ">": ">",
    "gte": ">=",
    "ge": ">=",
    ">=": ">=",
    "is_null": "is_null",
    "isnull": "is_null",
    "is null": "is_null",
    "is_not_null": "not_null",
    "not_null": "not_null",
    "notnull": "not_null",
    "isnotnull": "not_null",
    "is not null": "not_null",
    "contains": "contains",
}


class Refusal(ValueError):
    pass


def render_result(result):
    """The canonical JSON that is counted against the source-token allowance."""
    return json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def refuse(reason):
    return {"supported": False, "value": None, "receipt": None, "reason": reason}


def bounded(name, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise Refusal(f"{name} must be an integer from {low} to {high}")
    return value


def wire(value):
    if isinstance(value, bytes):
        return {"sqliteBlobHex": value.hex()}
    if isinstance(value, float) and not math.isfinite(value):
        return {"sqliteReal": "+Infinity" if value > 0 else "-Infinity"}
    if value is None or type(value) in (int, float, str, bool):
        return value
    raise Refusal("connection returned an unsupported original SQLite value")


@contextmanager
def snapshot(conn):
    """Keep schema, selected rows, support values and counts in one read snapshot."""
    savepoint = "row_selection_" + uuid4().hex
    cur = conn.cursor()
    cur.row_factory = None
    cur.execute("SAVEPOINT " + savepoint)
    try:
        yield cur
    except BaseException:
        cur.execute("ROLLBACK TO " + savepoint)
        raise
    finally:
        cur.execute("RELEASE " + savepoint)
        cur.close()


@dataclass
class Source:
    table: str
    definition: str
    columns: dict
    keys: list
    key_info: dict


def inspect(cur, table):
    if not isinstance(table, str) or not table or "\x00" in table:
        raise Refusal("an original main-database table name is required")
    kind = cur.execute("SELECT type,wr FROM pragma_table_list WHERE schema='main' AND name=?", (table,)).fetchone()
    if not kind or kind[0] != "table" or table.lower().startswith("sqlite_"):
        raise Refusal("source must be an ordinary original table in main")
    definition = cur.execute("SELECT sql FROM main.sqlite_schema WHERE name=? AND type='table'", (table,)).fetchone()[0]
    fields = cur.execute(
        "SELECT cid,name,pk,hidden FROM pragma_table_xinfo(?, 'main') ORDER BY cid", (table,)
    ).fetchall()
    names = {cid: name for cid, name, pk, hidden in fields if hidden == 0}
    if kind[1]:
        keys = [name for _, name in sorted((pk, name) for _, name, pk, hidden in fields if pk and hidden == 0)]
        if not keys:
            raise Refusal("the original primary key is unavailable")
        info = {"kind": "primary", "columns": keys}
    else:
        present = {name.lower() for _, name, _, _ in fields}
        alias = next((s for s in ("rowid", "_rowid_", "oid") if s not in present), None)
        if alias is None:
            raise Refusal("all original SQLite rowid names are shadowed")
        keys = [alias]
        info = {"kind": "rowid", "name": alias}
    return Source(table, definition, names, keys, info)


def normalize(source, plan):
    if type(plan) is not dict or set(plan) - {"select", "filters", "anyFilters", "distinct", "order", "limit"}:
        raise Refusal("unrecognized selection plan or plan field")

    def column(i):
        if type(i) is not int or i not in source.columns:
            raise Refusal("unknown original column index")
        return i

    def sequence(name, maximum):
        v = plan.get(name, [])
        if type(v) is not list or len(v) > maximum:
            raise Refusal(f"{name} must be a list of at most {maximum} entries")
        return v

    selected = [column(i) for i in sequence("select", 32)]
    if not selected:
        raise Refusal("select must contain at least one original column")
    n = {"select": selected}
    for group in ("filters", "anyFilters"):
        predicates = []
        for f in sequence(group, 32):
            if type(f) is not dict or set(f) - {"column", "operator", "value"}:
                raise Refusal("unrecognized filter field")
            c = column(f.get("column"))
            op = f.get("operator")
            if not isinstance(op, str) or op.lower() not in OPS:
                raise Refusal("unsupported filter operator")
            op = OPS[op.lower()]
            v = f.get("value")
            if op in ("is_null", "not_null"):
                if v is not None:
                    raise Refusal("a NULL predicate cannot take a non-null value")
            else:
                if "value" not in f:
                    raise Refusal("a filter value is required")
                if type(v) not in (int, float, str, bool, type(None)):
                    raise Refusal("filter values must be JSON scalars")
                if isinstance(v, str) and len(v) > 4096:
                    raise Refusal("literal exceeds the 4096-character budget")
                if type(v) is int and not -(2**63) <= v <= MAX_INT:
                    raise Refusal("SQLite integer out of range")
                if isinstance(v, float) and not math.isfinite(v):
                    raise Refusal("a finite filter value is required")
                if op == "contains" and not isinstance(v, str):
                    raise Refusal("contains requires a literal text value")
                if v is None:
                    if op not in ("=", "!="):
                        raise Refusal("use an explicit NULL predicate")
                    op = "is_null" if op == "=" else "not_null"
            pred = {"column": c, "operator": op}
            if op not in ("is_null", "not_null"):
                pred["value"] = v
            predicates.append(pred)
        if predicates:
            n[group] = predicates
    distinct = plan.get("distinct", False)
    if type(distinct) is not bool:
        raise Refusal("distinct must be boolean")
    if distinct:
        n["distinct"] = True
    order = []
    for o in sequence("order", 16):
        if type(o) is not dict or set(o) - {"column", "descending"}:
            raise Refusal("unrecognized order field")
        desc = o.get("descending", False)
        if type(desc) is not bool:
            raise Refusal("descending must be boolean")
        order.append({"column": column(o.get("column")), "descending": desc})
    if order:
        n["order"] = order
    if "limit" in plan:
        n["limit"] = bounded("limit", plan["limit"], 0, MAX_INT)
    return n


@dataclass
class Query:
    source: Source
    plan: dict
    columns: list
    from_where: str
    parameters: list
    key_expr: list
    cell_expr: list


def compile_query(source, normalized):
    cols = sorted(
        set(normalized["select"])
        | {p["column"] for k in ("filters", "anyFilters", "order") for p in normalized.get(k, [])}
    )
    expressions = []
    params = []
    for group, joiner in (("filters", " AND "), ("anyFilters", " OR ")):
        parts = []
        for f in normalized.get(group, []):
            ident = quote(source.columns[f["column"]])
            op = f["operator"]
            if op == "is_null":
                expr = ident + " IS NULL"
            elif op == "not_null":
                expr = ident + " IS NOT NULL"
            elif op == "contains":
                expr = f"instr({ident},?)>0"
                params.append(f["value"])
            else:
                expr = f"{ident} {op} ?"
                params.append(f["value"])
            parts.append(expr)
        if parts:
            expressions.append("(" + joiner.join(parts) + ")")
    clause = " FROM main." + quote(source.table)
    if expressions:
        clause += " WHERE " + " AND ".join(expressions)
    return Query(
        source,
        normalized,
        cols,
        clause,
        params,
        [quote(k) for k in source.keys],
        [quote(source.columns[i]) for i in cols],
    )


def source_row(source, raw, nkeys):
    key = [wire(x) for x in raw[:nkeys]]
    return [key[0] if source.key_info["kind"] == "rowid" else key, [wire(x) for x in raw[nkeys:]]]


def trace(cur, q, offset=0, limit=0):
    """Hash every qualifying original occurrence, including duplicates hidden by DISTINCT."""
    header = ["sqlite-row-selection-v1", q.source.table, q.source.definition, q.plan, q.source.key_info, q.columns]
    digest = hashlib.sha256((render_result(header) + "\n").encode())
    page = []
    count = 0
    sql = "SELECT " + ",".join(q.key_expr + q.cell_expr) + q.from_where + " ORDER BY " + ",".join(q.key_expr)
    for raw in cur.execute(sql, q.parameters):
        item = source_row(q.source, raw, len(q.key_expr))
        digest.update((render_result(item) + "\n").encode())
        if offset <= count < offset + limit:
            page.append(item)
        count += 1
    return digest.hexdigest(), count, page


def select_rows(cur, q, cap):
    n = q.plan
    keys = [f"k{i}" for i in range(len(q.key_expr))]
    cells = [f"c{i}" for i in q.columns]
    bindings = [f"{v} AS {k}" for v, k in zip(q.key_expr + q.cell_expr, keys + cells, strict=True)]
    by = [f"c{o['column']} " + ("DESC" if o["descending"] else "ASC") for o in n.get("order", [])]
    stable = ",".join(by + keys)
    visible = ",".join(keys + cells)
    sql = "WITH src AS (SELECT " + ",".join(bindings) + q.from_where + ")"
    stage = "src"
    if n.get("distinct"):
        projected = ",".join(f"c{i}" for i in n["select"])
        sql += f", reps AS (SELECT *,row_number() OVER(PARTITION BY {projected} ORDER BY {stable}) AS rep FROM src)"
        sql += ", candidates AS (SELECT * FROM reps WHERE rep=1)"
        stage = "candidates"
    rank_expr = "dense_rank() OVER(ORDER BY " + ",".join(by) + ")" if by else "1"
    sql += f", ranked AS (SELECT *,{rank_expr} AS grp,count(*) OVER() AS total FROM {stage})"
    sql += f" SELECT {visible},grp,total,max(grp) OVER() AS groups FROM ranked ORDER BY {stable} LIMIT ?"
    limit = n.get("limit", MAX_INT)
    take = min(limit, cap)
    records = cur.execute(sql, [*q.parameters, take + 1]).fetchall()
    total = records[0][-2] if records else 0
    if min(limit, total) > cap:
        raise Refusal("complete result exceeds the row cap")
    output = records[:take]
    has_ties = bool(by and total and records[0][-1] < total)
    boundary = bool(output and len(records) > len(output) and records[len(output)][-3] == output[-1][-3])
    ordering = {
        "specified": bool(by),
        "deterministic": True,
        "hasTies": has_ties if by else None,
        "limitBoundaryTie": boundary,
    }
    if n.get("distinct") and any(o["column"] not in n["select"] for o in n.get("order", [])):
        ordering["distinctRepresentative"] = "first original under requested order, then source key"
    body = []
    examples = []
    positions = [q.columns.index(i) for i in n["select"]]
    for r in output:
        example = source_row(q.source, r[:-3], len(keys))
        body.append([example[1][p] for p in positions])
        if len(examples) < 2:
            examples.append(example)
    return body, examples, total, ordering


def execute(conn, table, plan, row_cap=32, token_cap=700):
    """Return every planned row with its original-source receipt, or an explicit refusal."""
    try:
        cap = bounded("row_cap", row_cap, 1, MAX_ROWS)
        budget = bounded("token_cap", token_cap, 1, MAX_TOKENS)
        with snapshot(conn) as cur:
            source = inspect(cur, table)
            q = compile_query(source, normalize(source, plan))
            value, examples, total, ordering = select_rows(cur, q, cap)
            sha, matched, _ = trace(cur, q)
            receipt = {
                "table": table,
                "plan": q.plan,
                "columns": [[i, source.columns[i]] for i in q.columns],
                "key": source.key_info,
                "matched": matched,
                "candidates": total,
                "limited": len(value) < total,
                "ordering": ordering,
                "sha256": sha,
                "examples": examples,
            }
            result = {"supported": True, "value": value, "receipt": receipt}
            while examples and tokens(render_result(result)) > budget:
                examples.pop()
            if tokens(render_result(result)) > budget:
                raise Refusal("complete result and receipt exceed the token cap")
            return result
    except (Refusal, sqlite3.Error, UnicodeError, OverflowError) as e:
        return refuse(str(e))


def reopen(conn, table, receipt, offset=0, limit=32, token_cap=700):
    """Verify the original support digest and reopen a bounded page in original key order."""
    try:
        bounded("offset", offset, 0, MAX_INT)
        bounded("limit", limit, 1, MAX_ROWS)
        budget = bounded("token_cap", token_cap, 1, MAX_TOKENS)
        if type(receipt) is not dict or receipt.get("table") != table or not isinstance(receipt.get("sha256"), str):
            raise Refusal("receipt does not identify this original table")
        with snapshot(conn) as cur:
            src = inspect(cur, table)
            q = compile_query(src, normalize(src, receipt.get("plan")))
            sha, matched, page = trace(cur, q, offset, limit)
            if (
                len(receipt["sha256"]) != 64
                or not receipt["sha256"].isascii()
                or not hmac.compare_digest(sha, receipt["sha256"])
            ):
                raise Refusal("original source or selection digest changed")
            next_offset = offset + len(page)
            proof = {
                "sha256": sha,
                "columns": [[i, src.columns[i]] for i in q.columns],
                "key": src.key_info,
                "offset": offset,
                "nextOffset": next_offset if next_offset < matched else None,
                "matched": matched,
            }
            result = {"supported": True, "value": page, "receipt": proof}
            if tokens(render_result(result)) > budget:
                raise Refusal("requested proof page exceeds the token cap")
            return result
    except (Refusal, sqlite3.Error, UnicodeError, OverflowError) as e:
        return refuse(str(e))
