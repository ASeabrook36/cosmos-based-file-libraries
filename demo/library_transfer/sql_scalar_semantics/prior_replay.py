"""Reapply the new adapter to previously issued model expressions, strictly as a failure diagnosis."""

from collections import Counter
from contextlib import closing

from demo.library_transfer.bird_large_columns import stress
from demo.library_transfer.eval import study
from demo.library_transfer.sql_table_transfer import direct_study, native
from demo.library_transfer.sql_table_transfer import prepare as old
from demo.library_transfer.sql_table_transfer import replay as earlier

from . import adapter, grain, selection


def run():
    design = study.read(old.OUT / "selection.json")
    qs = {q["id"]: q for q in native.select()}
    earlier_results = {q["id"]: q for q in study.read(old.OUT / "results.json")["rows"]}
    observed = {(q["id"], q["tier"]): q for q in study.read(native.OUT / "answers.json") if q["arm"] == "typed"}
    direct = study.read(direct_study.OUT / "results.json")
    rows = []
    for row in direct["rows"]:
        uid, tier = row["id"], row["tier"]
        q = qs[uid]
        meta = design["sources"][q["member"] + "#" + q["table"]]
        plan = observed[uid, tier]["plan"]
        srcpath = old.CACHE / "spider-sql-transfer" / q["member"]
        with closing(adapter.NativeTable.open(srcpath, q["table"], meta["byteSHA"])) as src:
            gold = src.db.execute(q["sql"]).fetchone()[0]
            assert gold == earlier_results[uid]["publishedSQLValue"]
            vals = dict(
                id=uid, tier=tier, previousExact=row["exact"], previousWrong=row["confidentWrong"], reference=gold
            )
            if not plan:
                vals.update(nativeStatus="no chosen calculation", nativeValue=None)
            else:
                try:
                    result = src.calculate(plan)
                    option = (
                        grain.describe(src, q["question"], plan.get("filters", []))
                        if plan["op"].startswith("count")
                        else None
                    )
                    vals.update(
                        nativeStatus="ok",
                        nativeValue=result["answer"],
                        nativeMatches=earlier.matches([result["answer"]], gold),
                        nativeReceipt=result["receiptSHA"],
                        grain=option,
                    )
                except ValueError:
                    vals.update(nativeStatus="outside new SQL operation grammar", nativeValue=None)
            rows.append(vals)
    bird = study.read(stress.OUT / "selection.json")
    b = []
    for q in bird["selected"]:
        k = q["db"] + "#" + q["table"]
        meta = bird["tables"][k]
        with closing(adapter.NativeTable.open(stress.table_path(q["db"]), q["table"], meta["revision"])) as src:
            # Restore the authored COUNT(column); precomputed null counts had allowed the prior countRows form.
            form = dict(q["plan"], op="countNonNull", column=src.columns.index(q["counted"]))
            value = src.scalar(form)
            ref = src.db.execute(q["sql"]).fetchone()[0]
            assert value == ref
            b.append(dict(id=q["id"], value=value, source=src.revision, rows=meta["rows"]))
    study.write_once(
        selection.OUT / "previous-cases-diagnostic.json",
        dict(
            rows=rows,
            bird=b,
            source=study.filehash(native.OUT / "answers.json"),
            note="Post-hoc re-execution of previously seen model plans and published stress cases. Unsupported operators are kept as declines, not silently reinterpreted.",
        ),
    )
    print(
        Counter(r["nativeStatus"] for r in rows),
        [
            (v["id"], v["tier"], v["nativeStatus"], v.get("nativeValue"), v.get("reference"))
            for v in rows
            if v["previousWrong"]
        ],
    )


if __name__ == "__main__":
    run()
