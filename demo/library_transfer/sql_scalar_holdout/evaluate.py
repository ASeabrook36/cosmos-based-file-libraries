"""Check native eligibility and original executable answers on a fourth source benchmark."""

import json
from collections import Counter
from contextlib import closing
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.sql_scalar_semantics import adapter, grain, replay, selection
from demo.library_transfer.sql_table_transfer import prepare as p

from . import fetch

OUT = study.RECORDS / "sql-scalar-holdout"
HERE = Path(__file__).parent


def run():
    chosen = []
    counts = Counter()
    archives = {}
    for db in fetch.D:
        qs = fetch.CACHE / (db + "_test.json")
        archives[qs.name] = study.filehash(qs)
        for i, row in enumerate(json.loads(qs.read_bytes())):
            counts["screened"] += 1
            if selection.reject(row):
                counts["topic"] += 1
                continue
            try:
                table, plan, tokens = selection.parse(row["query"])
                path = fetch.CACHE / (db + ".sqlite")
                with closing(adapter.NativeTable.open(path, table)) as source:
                    fields = {n.casefold(): i for i, n in enumerate(source.columns)}
                    if "column" in plan:
                        plan["column"] = fields[plan["column"].casefold()]
                    for f in plan["filters"]:
                        f["column"] = fields[f["column"].casefold()]
                    archives[path.name] = source.revision
                    chosen.append(
                        dict(
                            id=db + "-" + str(i),
                            db=db,
                            table=source.table,
                            plan=plan,
                            sql=row["query"],
                            question=row["question"],
                        )
                    )
                counts["eligible"] += 1
            except p.Skip as e:
                counts[str(e)] += 1
    study.write_once(
        OUT / "selection.json",
        dict(
            inputs=archives,
            queries=chosen,
            counts=counts,
            protocol=study.filehash(HERE / "protocol.md"),
            source=study.filehash(Path(__file__)),
            adapter=study.filehash(Path(adapter.__file__)),
            originalRevision=fetch.PIN,
        ),
    )
    scores = []
    for q in chosen:
        path = fetch.CACHE / (q["db"] + ".sqlite")
        with closing(adapter.NativeTable.open(path, q["table"], archives[path.name])) as source:
            start = perf_counter()
            proof = source.calculate(q["plan"])
            compute_ms = (perf_counter() - start) * 1000
            value = replay.validate_card(source, proof, q["sql"])
            legacy = replay.legacy(source, q["plan"])
            result = dict(
                id=q["id"],
                db=q["db"],
                sqlValue=adapter.tagged(value),
                native=proof,
                legacySupported=legacy["complete"] and replay.equal(legacy["value"], value),
                legacy=legacy,
            )
            if q["plan"]["op"].startswith("count"):
                result["grain"] = grain.describe(source, q["question"], q["plan"]["filters"])
            scores.append(result)
    domains = {q["db"] for q in chosen}
    eligible = len(chosen) >= 12 and len(domains) >= 3
    assert not eligible, "Check all remaining independent native promotion conditions before any account call."
    study.write_once(
        OUT / "results.json",
        dict(
            selection=study.filehash(OUT / "selection.json"),
            rows=scores,
            promotion="declined on question and database counts; no new model inference",
        ),
    )
    print(counts, len(domains), sum(v["legacySupported"] for v in scores))


if __name__ == "__main__":
    run()
