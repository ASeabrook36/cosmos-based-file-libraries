"""Source-only typed calculations for two authenticated original table formats."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_scalar_semantics import adapter
from demo.library_transfer.sql_table_transfer import prepare as sql
from demo.library_transfer.verified_table_ops import operation
from demo.library_transfer.verified_table_ops import select as wtq

from .tables import key

MAX_VISIBLE = 700


def native_source(source):
    origin = source["origin"]
    if origin.get("archive") == sql.SHA:
        return "sqlite"
    if origin.get("archive") == wtq.COMMIT:
        return "tsv"
    raise ValueError("Unrecognized original source release")


def menu(source_row):
    sqlite = native_source(source_row) == "sqlite"
    return {
        "ops": sorted(adapter.AGGS if sqlite else operation.OP),
        "where": sorted(adapter.OPS if sqlite else operation.COMPARE),
        "columns": source_row["columns"],
        "rows": len(source_row["rows"]),
    }


def bounded_plan(source, plan):
    if not isinstance(plan, dict) or len(adapter.compact(plan).encode()) > 3500:
        raise ValueError("Expected one bounded table expression")
    op = plan.get("op")
    choices = menu(source)
    if not isinstance(op, str) or op not in choices["ops"]:
        raise ValueError("Unsupported operation on this source")
    allowed = {"op", "filters"}
    if op != "countRows":
        allowed.add("column")
    if op in {"argmin", "argmax"}:
        allowed.add("orderBy")
    elif op == "nth":
        allowed.add("index")
    elif op == "difference":
        allowed.add("rightFilters")
    if set(plan) - allowed or (allowed - {"filters"}) - set(plan):
        raise ValueError("Expression fields do not match this operation")
    if op == "nth" and (type(plan["index"]) is not int or plan["index"] < 1):
        raise ValueError("nth takes a positive position")
    fields = [plan[k] for k in ("column", "orderBy") if k in plan]
    prepared = dict(plan)
    for k in ("filters", "rightFilters"):
        if k not in plan:
            continue
        filters = plan[k]
        if not isinstance(filters, list) or len(filters) > 12:
            raise ValueError("Use at most twelve predicates in a filter")
        prepared[k] = []
        for f in filters:
            if not isinstance(f, dict) or set(f) - {"column", "operator", "value"}:
                raise ValueError("Invalid filter")
            comp = f.get("operator")
            if not isinstance(comp, str) or comp not in choices["where"]:
                raise ValueError("Unsupported filter on this source")
            fields.append(f.get("column"))
            f = dict(f)
            if comp in {"isNull", "notNull"}:
                if f.get("value") not in ("", None):
                    raise ValueError("NULL tests take no literal")
                f.pop("value", None)
            elif not isinstance(f.get("value"), str):
                raise ValueError("Supply a string literal; SQLite applies the original column affinity")
            prepared[k].append(f)
    if any(type(c) is not int or not 0 <= c < len(choices["columns"]) for c in fields):
        raise ValueError("Column does not exist in this table")
    return prepared


def original_tsv(source):
    member = source["origin"]["member"]
    if not isinstance(member, str) or not re.fullmatch(r"csv/[0-9]+-csv/[0-9]+\.tsv", member):
        raise ValueError("Unknown original table member")
    original = member.removesuffix("tsv") + "csv"
    expected_id = "wtq-" + key("source", original)[:12]
    with ZipFile(wtq.ZIP) as z:
        raw = z.read(wtq.PREFIX + member)
        meta = json.loads(z.read(wtq.PREFIX + original.replace("csv", "page").replace(".page", ".json")))
    if sql.digest(raw) != source["revision"] or source["id"] != expected_id or meta["title"] != source["title"]:
        raise ValueError("Original table identity or revision changed")
    with NamedTemporaryFile() as local:
        local.write(raw)
        local.flush()
        table = operation.Table.read(local.name)
    if (table.head != source["columns"] or table.rows != source["rows"] or
            source["rowIds"] != list(range(2, len(table.rows) + 2))):
        raise ValueError("Published cells differ from the indexed projection")
    return table


def tsv_calculate(source, plan):
    table = original_tsv(source)
    outcome = operation.execute(table, plan)
    if not outcome["certificate"]:
        raise ValueError(outcome["reason"])
    proof = outcome["receipt"]
    return outcome["answer"], proof["sourceDataRows"], len(proof["matchingRows"]), proof, outcome["receiptSHA256"]


def sql_calculate(source, plan):
    o = source["origin"]
    member, db, table = o["member"], o["database"], o["table"]
    if (not re.fullmatch(r"[A-Za-z0-9_]+", db) or
            member not in (sql.original("test", db), sql.original("dev", db))):
        raise ValueError("Unknown original database member")
    expected_id = "spider-" + key("source", member + "#" + table)[:12]
    if source["id"] != expected_id or source["title"] != db + " / " + table:
        raise ValueError("Original table identity changed")
    base = (sql.CACHE / "spider-sql-transfer").resolve()
    path = (base / member).resolve()
    if not path.is_relative_to(base):
        raise ValueError("Unrecognized database location")
    with closing(adapter.NativeTable.open(path, table, source["revision"])) as src:
        raw = src.db.execute(f"SELECT rowid, * FROM {sql.quote(src.table)} ORDER BY rowid").fetchall()
        if (src.columns != source["columns"] or [r[0] for r in raw] != source["rowIds"] or
                adapter.compact([r[1:] for r in raw]) != adapter.compact(source["rows"])):
            raise ValueError("Published cells differ from the indexed projection")
        proof = src.calculate(plan)
    return [proof["answer"]], proof["rows"], proof["matchedRows"], proof, proof["receiptSHA"]


def describe(plan, columns):
    def field(i):
        return f"{i}={columns[i]}"
    displayed = dict(plan)
    for k in ("column","orderBy"):
        if k in plan:
            displayed[k] = field(plan[k])
    for k in ("filters", "rightFilters"):
        if k in plan:
            displayed[k] = [dict(f, column=field(f["column"])) for f in plan[k]]
    return adapter.compact(displayed)


def execute(source_row, plan):
    """Return a bounded exact citation and its off-screen independently replayable certificate."""
    try:
        mode = native_source(source_row)
        expression = bounded_plan(source_row, plan)
        calc = sql_calculate if mode == "sqlite" else tsv_calculate
        value, count, matched, proof, receipt_id = calc(source_row, expression)
        body = (
            f"[C] {source_row['title']} | {describe(expression, source_row['columns'])} "
            f"| value {adapter.compact(value)} | inspected {count}/{count} original data rows; "
            f"matched {matched}"
        )
        if mode == "sqlite":
            body += f"; unknown predicate {proof['unknownRows']}"
            if value == [None]:
                body += "; result is SQL NULL"
        body += f" | receipt {receipt_id[:16]}"
        if tokens(body) > MAX_VISIBLE:
            raise ValueError("Complete result exceeds the available display budget")
        return body, dict(ok=True, id=receipt_id, revision=source_row["revision"], source=source_row["id"],
                          title=source_row["title"], expression=expression, answer=value,
                          dataRows=count, matchedRows=matched, proof=proof)
    except (ValueError, KeyError, TypeError, IndexError, OSError, sqlite3.Error, BadZipFile, OverflowError) as exc:
        # Never expose a partly evaluated or unauthenticated scalar.
        reason = str(exc)[:150] or "Unverifiable source or expression"
        return "Calculation unavailable. " + reason, dict(ok=False, reason=reason)


def verify(source_row, receipt):
    if not isinstance(receipt, dict) or receipt.get("ok") is not True:
        return False
    _, actual = execute(source_row, receipt.get("expression"))
    return actual == receipt
