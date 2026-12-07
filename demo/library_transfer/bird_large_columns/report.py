"""Independently reconstruct all records and time a real SQL engine as the cheaper compute control."""

from collections import Counter
from contextlib import closing
from statistics import median
from time import perf_counter
from zipfile import ZipFile

from demo.library_transfer.bird_table_transfer import nonnull
from demo.library_transfer.bird_table_transfer import run as bird
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_table_transfer import prepare as p
from demo.library_transfer.sql_table_transfer import replay

from . import stress


def check_source_panel(root):
    selection = study.read(root / "selection.json")
    rs = study.read(root / "results.json")["rows"]
    qs = {q["id"]: q for q in selection["selected"]}
    counts = Counter()
    with ZipFile(bird.SQLZIP) as arc:
        for r in rs:
            q = qs[r["id"]]
            meta = selection["sources"][q["db"] + "#" + q["table"]]
            doc = p.title(q["db"], q["table"])
            assert p.digest(arc.read(meta["member"])) == meta["byteSHA"]
            path = p.CACHE / "spider-sql-transfer" / meta["member"]
            assert study.filehash(path) == meta["byteSHA"]
            t, ids = p.source(path, q["table"], meta["columns"])
            assert t.sha == meta["sha"] and p.digest(p.compact(ids)) == meta["rowidSHA"]
            with closing(p.connect(path)) as cx:
                key = cx.execute(q["sql"]).fetchone()[0]
            assert key == r["publishedSQLValue"]
            src = Source(t.literal)
            proj, projected = replay.projected(t, doc, q["plan"])
            for arm, v in r["variants"].items():
                if arm == "full":
                    cells = None
                    known = False
                elif v.get("route") == "typed columns":
                    cells = projected
                    known = True
                    assert v["tokens"] == tokens(proj)
                else:
                    cap = int(arm.removeprefix("ordinary").removeprefix("projected"))
                    ordinary = r["variants"]["ordinary" + str(cap)]
                    packet = Packet(src, doc, cap)
                    text = "\n\n".join([p.prefix(t, doc), *[packet.card(a, b) for a, b in ordinary["ranges"]]])
                    assert p.digest(text) == ordinary["packetSHA"] and tokens(text) == v["tokens"] <= cap
                    cells = replay.visible(t, ordinary["ranges"])
                    known = True
                check = replay.audited(t, q["plan"], cells, meta, ids, known)
                assert (
                    check["receiptSHA"] == v["receiptSHA"]
                    and check["complete"] == v["complete"]
                    and check["answer"] == v["answer"]
                )
                assert v["supported"] == bool(v["complete"] and replay.matches(v["answer"], key))
                counts["receipts"] += 1
            counts["questions"] += 1
    study.write_once(
        root / "verification.json",
        dict(
            **counts, selection=study.filehash(root / "selection.json"), results=study.filehash(root / "results.json")
        ),
    )
    return rs


def verify_stress():
    root = stress.OUT
    d = study.read(root / "results.json")
    s = study.read(root / "selection.json")
    qs = {q["id"]: q for q in s["selected"]}
    cards = {}
    lat = {}
    latpath = root / "native-sql-timing.json"
    for k, v in d["builds"].items():
        m = s["tables"][k]
        path = stress.table_path(m["db"])
        assert study.filehash(path) == m["revision"]
        c, _ = stress.inventory(m, path)
        f = root / "source-inventories" / (v["handle"] + ".json")
        assert c == study.read(f) and study.filehash(f) == v["hash"]
        cards[k] = c
    for v in d["rows"]:
        q = qs[v["id"]]
        k = q["db"] + "#" + q["table"]
        m = s["tables"][k]
        card = cards[k]
        path = stress.table_path(q["db"])
        with closing(p.connect(path)) as cx:
            original = cx.execute(q["sql"]).fetchall()
            assert original == [(v["sqlValue"],)]
            if "permissiveSensitivity" in v:
                assert v["full"] is None and not v["fullCorrect"] and set(v["incomparableValues"]) == {""}
                numeric = [f["column"] for f in q["plan"]["filters"] if f["operator"] in ("gt", "gte", "lt", "lte")]
                nonnull_empty = 0
                null = 0
                for c in numeric:
                    col = p.quote(m["columns"][c])
                    table = p.quote(q["table"])
                    null += cx.execute(f"SELECT count(*) FROM {table} WHERE {col} IS NULL").fetchone()[0]
                    nonnull_empty += cx.execute(
                        f"SELECT count(*) FROM {table} WHERE typeof({col})='text' AND trim({col})=''"
                    ).fetchone()[0]
                assert null > 0 and nonnull_empty == 0 and v["permissiveSensitivity"]["fullCorrect"]
            else:
                reproduced = stress.run_one(m, q, card)
                for field in ("full", "fullCorrect", "hist", "histCorrect", "predicateStreamSHA", "views", "rowidSHA"):
                    assert reproduced[field] == v[field]
            if not latpath.exists():
                samples = []
                for _ in range(7):
                    t = perf_counter()
                    result = cx.execute(q["sql"]).fetchall()
                    samples.append((perf_counter() - t) * 1000)
                    assert result == original
                lat[q["id"]] = dict(
                    medianMs=median(samples),
                    samplesMs=samples,
                    indexes=[r[-1] for r in cx.execute("EXPLAIN QUERY PLAN " + q["sql"])],
                )
    if not latpath.exists():
        study.write_once(
            latpath,
            dict(repeats=7, cases=lat, method="read-only original, warm SQLite connection, unchanged upstream SQL"),
        )
    study.write_once(
        root / "verification.json",
        dict(
            reconstructedTables=len(cards),
            rows=len(qs),
            source=study.filehash(root / "selection.json"),
            results=study.filehash(root / "results.json"),
            nativeSQLite=study.filehash(latpath),
        ),
    )
    return s, d, study.read(latpath)


def report():
    a = check_source_panel(bird.OUT)
    b = check_source_panel(nonnull.OUT)
    s, d, lat = verify_stress()
    r = d["rows"]
    builds = d["builds"]
    sums = lambda vs, key: sum(v[key] for v in vs)
    output = [
        "# Larger database records put the raw evidence limit in view",
        "An independent BIRD trial covered 20 human questions on nine original tables in five domains. The physical tables contained 17,686–174,285 rows. Given the correctly specified counting operation, a source scan supplied the published SQLite value and covered every required row on 18 of 20 questions. A reader that received the exact predicate columns and even saw matching rows first certified none at 900 or 5,000 tokens. It nevertheless reached the correct number on 12 and 15 questions respectively. This makes the distinction between answering correctly and proving that all matching rows were counted visible.",
        "These are disjoint questions selected from an independent benchmark, using its authors’ corrected questions, executable SQL and original SQLite sources. A registered source-only screening step chose all programs before execution. All methods knew the correct table and operation. The evaluator gave this raw-text control matching original rows first and withheld the number of additional matches. There are no model answers in this study. [Original corrected BIRD release](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) · [Pinned original database archive](https://huggingface.co/datasets/HAL-9001/bird-dev/tree/837584317bf7e3d86a3f6d257bd5553b7e03e171)",
        "## Transfer at the original source limits",
        "| Eligible questions | Size | Raw hybrid 900 | Exact columns 900 | Raw hybrid 5,000 | Exact columns 5,000 | Complete action |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for lab, vs in (("Original aggregate grammar", a), ("Certified non-null COUNT(column)", b)):
        for size in ("medium", "large"):
            xs = [v for v in vs if v["bin"] == size]
            output.append(
                "| "
                + lab
                + " | "
                + ("901–5,000" if size == "medium" else "Above 5,000")
                + " | "
                + " | ".join(
                    f"{sum(q['variants'][k]['supported'] for q in xs)}/{len(xs)}"
                    for k in ("ordinary900", "projected900", "ordinary5000", "projected5000", "full")
                )
                + " |"
            )
    output.extend(
        [
            "",
            "The original physical limits allowed 25,000 rows, 32 columns and up to 160,000 primary source tokens. Only 6 of 1,534 published questions met the full original grammar and source limits within the registered domains. The first supplement accepted another 9 by verifying that a counted column had zero NULLs in its current source revision, making COUNT(column) equivalent to a physical row count. Other programs involved unsupported joins, expressions, conditions, domains or larger sources. Of 25 further physically oversized cases eligible for the streaming stress test, 20 distinct questions survived deduplication and source balancing. Across these three screens, 40 of the 1,534 original questions qualified and 35 were selected. More general joins and grouping were outside the capability tested.",
            "## When the source has more than 17,000 rows",
            "| Method on the 20 stress questions | Correct values | Completely supported |",
            "|---|---:|---:|",
            f"| Matching original rows first, 900 | {sum(x['views']['900']['correct'] for x in r)}/20 | {sum(x['views']['900']['supported'] for x in r)}/20 |",
            f"| Matching original rows first, 5,000 | {sum(x['views']['5000']['correct'] for x in r)}/20 | {sum(x['views']['5000']['supported'] for x in r)}/20 |",
            f"| Ingestion-time per-column frequency counts | {sums(r, 'histCorrect')}/20 | {sums(r, 'histCorrect')}/20 |",
            f"| Streaming the required columns of every original row | {sums(r, 'fullCorrect')}/20 | {sums(r, 'fullCorrect')}/20 |",
            "",
            "California school records, a card catalog, a Q&A community, Formula 1 standings and student-club ZIP codes contributed cases. The original school table had 49 columns and the card table had 74. A cap on document text width had previously excluded both. Reading only the original predicate columns made exhaustive inspection practical. Every result stores the original database revision, physical row ID digest and hash of the predicate values examined.",
            "The two strict streaming failures involved missing numeric inputs. Original vote and post records contain SQL NULLs for a numerical comparison. The generic table reader correctly declined incomparable source data. Under a separate sensitivity treating missing predicate values as nonmatches, both results matched SQLite (87 and 7), bringing the count to 20/20. A verification query confirmed that the problematic fields contained actual SQL NULLs and no stored blank strings. This behavior belongs to the source's comparison semantics.",
            "## What preprocessing bought",
            f"At ingestion the local service measured exact value frequencies for every source column with at most 256 distinct values. It spent {sum(x['ms'] for x in builds.values()) / 1000:.1f} seconds on nine original tables and retained {sum(x['bytes'] for x in builds.values()):,} serialized bytes for {sum(x['eligibleColumns'] for x in builds.values())}/{sum(x['columns'] for x in builds.values())} columns. The index could supply 5/20 full answers immediately. Ten other questions needed multiple predicate columns. The frequency of each value in isolation leaves their overlap unknown. Three involved a column above the cardinality limit and two hit the missing-value rule.",
            f"Across all 20 cases, warm SQLite executing the original published query took a median {median(t['medianMs'] for t in lat['cases'].values()):.2f} ms (seven repetitions per case). On the five cases with a usable precomputed frequency inventory, its in-memory lookup took a median {median(x['histMs'] for x in r if x['histCorrect']):.3f} ms and direct SQLite took {median(lat['cases'][x['id']]['medianMs'] for x in r if x['histCorrect']):.2f} ms. Both bypass returning entire tables as model text. The existing database already performs exact queries efficiently. Feature activation and source scope remain the relevant product questions.",
            "[Primary receipts](bird-table-transfer/results.json) · [Non-null supplement](bird-table-nonnull/results.json) · [Large-source records](bird-large-counts/results.json) · [Streaming replay verification](bird-large-counts/verification.json) · [Original SQLite timings](bird-large-counts/native-sql-timing.json) · [Source-only scale protocol](../../demo/library_transfer/bird_large_columns/protocol.md)",
        ]
    )
    body = "\n\n".join(output[:4]) + "\n\n" + "\n".join(output[4:]) + "\n"
    path = study.RECORDS / "bird-large-table-transfer.md"
    if path.exists():
        assert path.read_text() == body
    else:
        path.write_text(body)
    print(path)


if __name__ == "__main__":
    report()
