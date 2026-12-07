"""Compare frozen original human queries and mechanically check the sources behind every scalar."""

import math
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.sql_table_transfer import prepare as prior
from demo.library_transfer.verified_table_ops import operation

from . import adapter, grain, selection


def equal(a, b):
    if b is None:
        return a is None
    if a is None:
        return False
    if type(b) in (int, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-8)
        except (ValueError, TypeError, OverflowError):
            return False
    return a == b


def legacy(src, plan):
    if plan["op"] == "countNonNull" or any(f["operator"] in ("isNull", "notNull") for f in plan.get("filters", [])):
        return dict(value=None, complete=False, reason="unsupported operation")
    _, _, _, cols = src.query(plan)
    select = ",".join(src.column(c) for c in cols) if cols else "rowid"
    phys = src.db.execute(f"SELECT {select} FROM {prior.quote(src.table)} ORDER BY rowid")
    rows = [["" if v is None else str(v) for v in row] for row in phys]
    t = operation.Table(src.revision, [src.columns[c] for c in cols] or ["rowid"], rows, "", {})
    p = dict(
        op=plan["op"],
        filters=[
            dict(column=cols.index(f["column"]), operator=f["operator"], value=str(f["value"]))
            for f in plan.get("filters", [])
        ],
    )
    if "column" in plan:
        p["column"] = cols.index(plan["column"])
    r = operation.execute(t, p)
    return dict(
        value=r["answer"][0] if r["answer"] and len(r["answer"]) == 1 else None,
        complete=bool(r["certificate"]),
        reason=r["reason"],
    )


def validate_card(src, card, sql):
    original = src.db.execute(sql).fetchall()
    assert len(original) == len(original[0]) == 1
    assert adapter.tagged(original[0][0]) == card["answer"], (sql, original, card["answer"])
    for offset in {0, max(0, card["rows"] - 2)}:
        page = src.reopen(card, offset, 2)
        assert len(page["rows"]) == min(2, card["rows"] - offset)
        for row in page["rows"]:
            if not card["columns"]:
                continue
            fields = ", ".join(prior.quote(c) for c in card["columns"])
            source = src.db.execute(
                f"SELECT {fields} FROM {prior.quote(src.table)} WHERE rowid=?", (row[0],)
            ).fetchone()
            assert [adapter.tagged(v) for v in source] == row[2:]
    return original[0][0]


def source_probes(src, data):
    candidates = []

    def add(kind, i, plan, rhs):
        salt = prior.order("probe/" + src.table + "/" + str(i) + "/" + kind + "/" + adapter.compact(rhs))
        candidates.append((salt, dict(kind=kind, source=data, plan=plan, operand=rhs)))

    # Fixed, source-order sample of up to 32,000 physical values per table. All subsequent execution uses every row.
    width = len(src.columns)
    sample = src.db.execute(
        f"SELECT * FROM {prior.quote(src.table)} ORDER BY rowid LIMIT ?", (min(3000, max(32, 32000 // width)),)
    ).fetchall()
    for i in range(width):
        vals = [row[i] for row in sample]
        nonnull = [v for v in vals if v is not None and not isinstance(v, bytes)]
        if not nonnull:
            continue

        def count(op, value):
            return dict(op="countRows", filters=[dict(column=i, operator=op, value=value)])

        if any(v is None for v in vals):
            add("null-preserving-count", i, dict(op="countNonNull", column=i, filters=[]), None)
            add("null-inequality", i, count("neq", nonnull[0]), nonnull[0])
            if all(isinstance(v, (int, float)) for v in nonnull):
                add("null-numeric-predicate", i, count("gte", nonnull[0]), nonnull[0])
        strings = sorted({v for v in nonnull if isinstance(v, str) and 0 < len(v) <= 45}, key=prior.order)
        if strings:
            a = next((v for v in strings if v.strip() and v != v.strip()), None)
            if a is not None:
                add("space-sensitive-literal", i, count("eq", a.strip()), a.strip())
            a = next((v for v in strings if v.swapcase() != v), None)
            if a is not None:
                add("case-sensitive-literal", i, count("eq", a.swapcase()), a.swapcase())
            if any(v in ("", "NULL", "N/A", "-") for v in vals) or len({v.casefold() for v in strings}) < len(strings):
                add("distinct-stored-values", i, dict(op="countDistinct", column=i, filters=[]), None)
    return candidates


def run():
    out = selection.OUT
    d = study.read(out / "selection.json")
    for f, h in d["seal"].items():
        assert study.filehash(study.ROOT / f) == h
    study.write_once(
        out / "execution-lock.json",
        dict(source=study.filehash(Path(__file__)), selection=study.filehash(out / "selection.json")),
    )
    grouped = defaultdict(list)
    for q in d["questions"].values():
        grouped[q["source"]].append(q)
    candidates = []
    for name, m in d["sources"].items():
        path = prior.CACHE / "spider-sql-transfer" / m["member"]
        with closing(adapter.NativeTable.open(path, m["table"], m["revision"])) as src:
            candidates += source_probes(src, name)
    # Retain up to 30 per phenomenon, first one per database, then fill; freeze probes before running any reference.
    found = []
    for kind in sorted({v["kind"] for _, v in candidates}):
        selected = []
        seen = set()
        tail = []
        for _, v in sorted(
            ((salt, v) for salt, v in candidates if v["kind"] == kind), key=lambda pair: (pair[0], pair[1]["source"])
        ):
            db = d["sources"][v["source"]]["db"]
            if db not in seen:
                selected.append(v)
                seen.add(db)
            else:
                tail.append(v)
        found += (selected + tail)[:30]
    study.write_once(out / "probes.json", dict(selection=study.filehash(out / "selection.json"), probes=found))
    probe_results = []
    rows = []
    for name, m in d["sources"].items():
        path = prior.CACHE / "spider-sql-transfer" / m["member"]
        with closing(adapter.NativeTable.open(path, m["table"], m["revision"])) as src:
            for q in grouped[name]:
                begin = perf_counter()
                card = src.calculate(q["plan"])
                native_ms = (perf_counter() - begin) * 1000
                key = validate_card(src, card, q["sql"])
                start = perf_counter()
                orig = src.db.execute(q["sql"]).fetchone()[0]
                sql_ms = (perf_counter() - start) * 1000
                assert orig == key
                old = legacy(src, q["plan"])
                outrow = dict(
                    id=q["id"],
                    source=name,
                    split=q["split"],
                    op=q["plan"]["op"],
                    sqlValue=adapter.tagged(key),
                    proof=card,
                    nativeMatches=True,
                    ordinarySQLms=sql_ms,
                    receiptMs=native_ms,
                    legacy=old,
                    legacyMatches=old["complete"] and equal(old["value"], key),
                )
                if q["id"] in d["grain"]:
                    decision = grain.describe(src, q["question"], q["plan"]["filters"])
                    single = decision["value"]
                    outrow["grain"] = dict(
                        **decision,
                        rowCorrect=equal(decision["originalRows"], key),
                        singleCorrect=single is not None and equal(single, key),
                        offeredCovers=decision["status"] == "two labelled counts"
                        and (equal(key, decision["originalRows"]) or equal(key, decision["distinctValue"])),
                    )
                rows.append(outrow)
            for probe in [v for v in found if v["source"] == name]:
                plan = probe["plan"]
                card = src.calculate(plan)
                old = legacy(src, plan)
                # Separate standard SQLite formulation, conditional SUM scans physical rows and applies the configured collation.
                if plan["op"] == "countRows":
                    f = plan["filters"][0]
                    terms = {"eq": "=", "neq": "!=", "gte": ">="}
                    quoted = src.column(f["column"])
                    rawsql = f"SELECT SUM(CASE WHEN {quoted} {terms[f['operator']]} ? THEN 1 ELSE 0 END) FROM {prior.quote(src.table)}"
                    reference = src.db.execute(rawsql, (f["value"],)).fetchone()[0]
                elif plan["op"] == "countNonNull":
                    reference = src.db.execute(
                        f"SELECT SUM({src.column(plan['column'])} IS NOT NULL) FROM {prior.quote(src.table)}"
                    ).fetchone()[0]
                else:
                    c = src.column(plan["column"])
                    reference = src.db.execute(
                        f"SELECT COUNT(*) FROM (SELECT {c} FROM {prior.quote(src.table)} WHERE {c} IS NOT NULL GROUP BY {c})"
                    ).fetchone()[0]
                assert equal(card["answer"], reference)
                probe_results.append(
                    dict(
                        source=name,
                        kind=probe["kind"],
                        reference=reference,
                        actual=card["answer"],
                        receiptSHA=card["receiptSHA"],
                        legacy=old,
                        legacyMatches=old["complete"] and equal(old["value"], reference),
                    )
                )
    assert len(rows) == len(d["questions"]) and len(probe_results) == len(found)
    study.write_once(
        out / "results.json",
        dict(
            rows=rows,
            probes=probe_results,
            source=study.filehash(out / "execution-lock.json"),
            probeSHA=study.filehash(out / "probes.json"),
        ),
    )
    print("Complete", len(rows), len(probe_results), flush=True)


if __name__ == "__main__":
    run()
