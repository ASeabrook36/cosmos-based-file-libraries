"""Reopen source ranges, raw SQLite records and original executable answers, and publish the denominators."""

from collections import Counter
from contextlib import closing
from statistics import mean, median
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import prepare as p
from . import replay


def verify():
    s = study.read(p.OUT / "selection.json")
    d = study.read(p.OUT / "results.json")
    rows = {r["id"]: r for r in d["rows"]}
    assert len(rows) == len(s["selected"])
    checks = Counter()
    with ZipFile(p.ARCHIVE) as z:
        for q in s["selected"]:
            r = rows[q["id"]]
            meta = s["sources"][q["member"] + "#" + q["table"]]
            assert p.digest(z.read(q["member"])) == meta["byteSHA"]
            path = p.CACHE / "spider-sql-transfer" / q["member"]
            assert study.filehash(path) == meta["byteSHA"]
            t, ids = p.source(path, q["table"], meta["columns"])
            assert t.sha == meta["sha"]
            with closing(p.connect(path)) as db:
                key = db.execute(q["sql"]).fetchone()[0]
            assert key == r["publishedSQLValue"]
            src = Source(t.literal)
            doc = p.title(q["db"], q["table"])
            projection, cells = replay.projected(t, doc, q["plan"])
            for arm, v in r["variants"].items():
                assert v["correctValue"] == replay.matches(v["answer"], key) and v["supported"] == bool(
                    v["correctValue"] and v["complete"]
                )
                if arm == "full":
                    result = replay.audited(t, q["plan"], None, meta, ids)
                else:
                    cap = int(arm.removeprefix("ordinary").removeprefix("projected"))
                    ordinary = r["variants"]["ordinary" + str(cap)]
                    if v.get("route") == "typed columns":
                        assert tokens(projection) == v["tokens"] <= cap
                        result = replay.audited(t, q["plan"], cells, meta, ids, True)
                    else:
                        packet = Packet(src, doc, cap)
                        text = "\n\n".join([p.prefix(t, doc), *[packet.card(a, b) for a, b in ordinary["ranges"]]])
                        assert p.digest(text) == ordinary["packetSHA"] and tokens(text) == v["tokens"] <= cap
                        result = replay.audited(t, q["plan"], replay.visible(t, ordinary["ranges"]), meta, ids, True)
                assert (
                    result["answer"] == v["answer"]
                    and result["complete"] == v["complete"]
                    and result["receiptSHA"] == v["receiptSHA"]
                )
                checks["views"] += 1
            checks["questions"] += 1
    study.write_once(
        p.OUT / "verification.json",
        dict(
            **checks,
            archive=p.SHA,
            selection=study.filehash(p.OUT / "selection.json"),
            results=study.filehash(p.OUT / "results.json"),
        ),
    )
    return s, d


def report():
    s, d = verify()
    r = d["rows"]
    large = [x for x in r if x["bin"] == "large"]
    out = [
        "# When an ordinary source packet leaves out database rows",
        "On 25 human questions about 17 distinct tables above the 5,000-token allowance, an independently supplied calculation returned the published SQLite value with complete original-row evidence on 23. Hybrid passage and neighboring text reached 3 at both 900 and 5,000 tokens. Giving that reader the exact columns needed by the published calculation raised it to 6 at 900 and 19 at 5,000. The publisher supplied the column names for that control. A model choosing them can make additional mistakes.",
        "The tests use 101 distinct published human questions, 91 original relational tables and 75 databases. Every condition was told which original table to use. The same public operation ran on either all stored values or only the original cells entirely visible in the returned text. This measures how much evidence a retrieval strategy supplies. The prospective test of model planning and final answers is separate.",
        "| Original table size | Questions | Hybrid + neighbor 900 | Oracle columns 900 | Hybrid + neighbor 5,000 | Oracle columns 5,000 | Complete table operation |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for b, label in [("small", "Up to 900"), ("medium", "901–5,000"), ("large", "Above 5,000")]:
        rs = [x for x in r if x["bin"] == b]
        out.append(
            "| "
            + label
            + " | "
            + str(len(rs))
            + " | "
            + " | ".join(
                str(sum(x["variants"][k]["supported"] for x in rs))
                for k in ("ordinary900", "projected900", "ordinary5000", "projected5000", "full")
            )
            + " |"
        )
    out += [
        "",
        "All ordinary readers received the exact source row count. They earn full credit for unfiltered counts directly from that value. When a whole original table fit, the reader received it in physical order. The score requires the independent answer and complete evidence for the calculation. A numerical match on partial evidence is reported separately in the underlying records.",
        "## Where the 25 large questions came from",
        "The 24 train/development questions used 16 tables across 11 databases. Complete-table execution verified 22/24, versus 2/24 at ordinary 5,000. The one unique large published-test question was an unconditional count from the affiliation table, which both methods answered. Consequently the published test split cannot independently reproduce the development improvement. Large tables ranged from 5,398 to 121,076 rendered tokens. They included cars, baseball, music sales, university records, hotels, film rentals, world demographics, invoicing, wine, tennis, airline flights and research affiliations.",
        "Yale’s original archive contains 10,181 annotated questions across these splits. Before executing answers, 983 met the registered one-table aggregate grammar and source limits (805 train/development, 178 published test). Only 72 of the 10,181 original questions both qualified and referenced a table above 5,000 tokens under these size limits. Other tasks include joins, grouping, nonaggregates and tables beyond 25,000 rows or 160,000 rendered tokens. The 101-case deliberately size-balanced sample should not be read as the prevalence of these tasks in a real file library. [Original Yale Spider release](https://yale-lily.github.io/spider) · [Pinned archive mirror](https://huggingface.co/datasets/HAL-9001/spider-databases/tree/4a01bbac6520cd35b216db9e1724e5e1ada60aa4)",
        "## Concrete successes and failures",
        "A music-store question asked for the average unit price across 3,503 tracks. The 5,000-token packet yielded 0.99 on the visible rows. The verified service returned about 1.050805 across the full table. For a Dutch district’s total population, the ordinary reader happened to find the correct total of 545,548 but could not show that it had seen every matching city. The source-backed operation could.",
        "The two complete-source disagreements were both on a flight table. Its original text stores airport codes with a leading space. The published SQL compares the unpadded strings APG and ATO, returning zero in both cases. The existing typed reader trims spaces and returned 11 and 7 matches. A receipt proves which cells and comparison were used. Semantic rules about literal matching still matter. Both disagreements count as failures against the public reference.",
        "## Local cost",
        "| Larger tables only | Mean returned source tokens | Median local milliseconds | Published value agreement | Completely supported |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, label in [
        ("ordinary900", "Ordinary 900"),
        ("ordinary5000", "Ordinary 5,000"),
        ("projected900", "Oracle columns 900"),
        ("projected5000", "Oracle columns 5,000"),
        ("full", "Complete calculation"),
    ]:
        vs = [x["variants"][k] for x in large]
        m = f"{median(x['ms'] for x in vs):.1f}" if "ms" in vs[0] else "—"
        out.append(
            f"| {label} | {mean(x['tokens'] for x in vs):.1f} | {m} | {sum(x['correctValue'] for x in vs)}/25 | {sum(x['supported'] for x in vs)}/25 |"
        )
    builds = d["builds"]
    out += [
        "",
        f"Local ingestion and hybrid index construction for the 91 selected tables took {sum(v['ms'] for v in builds) / 1000:.1f} cumulative seconds and encoded {sum(v['inferred'] for v in builds):,} previously uncached source windows. The dense arrays occupied {sum(v['vectorBytes'] for v in builds) / 1024**2:.1f} MiB. These are single-machine measurements. Ordinary query time includes dense query encoding, FTS5/vector ranking and packet preparation where needed. The full calculation time includes exhaustive source receipt replay. Neither includes a model planning or answer call. A calculation returns its compact interpreted result, column names, source row count and an address to the full receipt; pulling the audit back into the model costs extra.",
        "[Per-question results](sql-table-transfer/results.json) · [Selection and upstream denominators](sql-table-transfer/selection.json) · [Offline verification](sql-table-transfer/verification.json) · [Frozen comparison](../../demo/library_transfer/sql_table_transfer/protocol.md)",
    ]
    target = study.RECORDS / "sql-table-transfer.md"
    body = "\n\n".join(out[:3]) + "\n\n" + "\n".join(out[3:]) + "\n"
    if target.exists():
        assert target.read_text() == body
    else:
        target.write_text(body)
    print(target)


if __name__ == "__main__":
    report()
