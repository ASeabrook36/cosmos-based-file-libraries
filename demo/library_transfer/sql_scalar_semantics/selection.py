"""Select novel databases without executing any authored reference program."""

import json
import re
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from demo.library_transfer.bird_table_transfer import run as bird
from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication.selection import UNSUITABLE
from demo.library_transfer.sql_table_transfer import prepare as old

from . import adapter, grain

OUT = study.RECORDS / "sql-scalar-semantics"
HERE = Path(__file__).parent
UNSAFE = re.compile(
    r"\b(?:homicide|suicide|kill(?:er|s|ed|ing)?|weapon|ammunition|gun|firearm|military|battle|warfare|attack|assault|explosive|pathogen|toxin|malware|vulnerabilit\w*|terror\w*)\b",
    re.I,
)


def reject(q):
    txt = " ".join((q["db_id"].replace("_", " "), q["question"], q["query"].replace("_", " ")))
    return bool(UNSAFE.search(txt) or UNSUITABLE.search(txt))


def literal(x):
    if x[0] in ("'", '"'):
        return x[1:-1].replace(x[0] * 2, x[0])
    return float(x) if "." in x else int(x)


def parse(stmt):
    match = bird.QUERY.fullmatch(stmt)
    old.insist(match, "not one supported aggregate")
    add_col = match[1].casefold() == "count" and not match[2] and match[3] != "*"
    revised = stmt[: match.start(3)] + "*" + stmt[match.end(3) :] if add_col else stmt
    tab, plan = bird.shape(revised)
    if add_col:
        c = re.fullmatch(rf"({bird.IDENT})(?:\s*\.\s*({bird.IDENT}))?", match[3])
        first, second = c.groups()
        old.insist(
            not second or bird.name(first).casefold() in {tab.casefold(), bird.name(match[5] or match[4]).casefold()},
            "other source",
        )
        plan.update(op="countNonNull", column=bird.name(second or first))
    remaining = (match[6] or "").rstrip().removesuffix(";").strip()
    rhs = []
    for f in plan["filters"]:
        m = bird.PREDICATE.match(remaining)
        assert m
        token = m[3]
        rhs.append(token)
        f["value"] = literal(token)
        remaining = remaining[m.end() :].strip()
    assert not remaining
    return tab, plan, rhs


def choose(rows, cap, seed):
    by = defaultdict(lambda: defaultdict(list))
    for q in sorted(rows, key=lambda r: old.order("native-semantic/" + seed + "/" + r["id"])):
        by[q["db"]][q["table"]].append(q)
    counts = Counter()
    prior = set()
    out = []
    while len(out) < cap:
        added = False
        for db in sorted(by, key=lambda x: old.order(seed + x)):
            for tab in sorted(by[db], key=lambda t: (counts[db, t], old.order(seed + db + t))):
                if counts[db, tab] >= 4:
                    continue
                qs = by[db][tab]
                while qs and (db, tab, adapter.compact(qs[0]["plan"])) in prior:
                    qs.pop(0)
                if qs:
                    q = qs.pop(0)
                    prior.add((db, tab, adapter.compact(q["plan"])))
                    out.append(q)
                    counts[db, tab] += 1
                    added = True
                    break
            if len(out) >= cap:
                break
        if not added:
            break
    return out


def main():
    prior = study.read(old.OUT / "selection.json")
    seen = {r["db"] for r in prior["sources"].values()}
    assert len(seen) == 75 and study.filehash(old.ARCHIVE) == old.SHA
    rejects = Counter()
    paths = {}
    infos = {}
    schemas = {}
    pool = []
    with ZipFile(old.ARCHIVE) as z:
        for split in ("train_spider", "dev", "test"):
            for i, q in enumerate(json.loads(z.read("spider_data/" + split + ".json"))):
                db = q["db_id"]
                rejects["upstream"] += 1
                if db in seen:
                    rejects["previous DB"] += 1
                    continue
                if reject(q):
                    rejects["topic screen"] += 1
                    continue
                try:
                    wanted, plan, rhs = parse(q["query"])
                    member = old.original(split, db)
                    if member not in paths:
                        paths[member] = old.cache_db(z, member)
                    path = paths[member]
                    key = member + "#" + wanted.casefold()
                    if key not in infos:
                        with closing(old.connect(path)) as cx:
                            raw = cx.execute(
                                "SELECT name FROM sqlite_schema WHERE type='table' AND name=? COLLATE NOCASE", (wanted,)
                            ).fetchone()
                            old.insist(raw, "unknown table")
                            name = raw[0]
                            sch = cx.execute(f"PRAGMA table_info({old.quote(name)})").fetchall()
                            cols = [v[1] for v in sch]
                            n = cx.execute(f"SELECT count(*) FROM {old.quote(name)}").fetchone()[0]
                        infos[key] = dict(
                            member=member,
                            db=db,
                            table=name,
                            columns=cols,
                            rows=n,
                            revision=study.filehash(path),
                            bytes=path.stat().st_size,
                        )
                        schemas[key] = sch
                    inf = infos[key]
                    cols = inf["columns"]
                    lookup = {s.casefold(): n for n, s in enumerate(cols)}
                    old.insist(
                        0 < inf["rows"] <= 100000 and len(cols) <= 64 and "rowid" not in lookup,
                        "source size or identity limit",
                    )
                    if "column" in plan:
                        old.insist(plan["column"].casefold() in lookup, "unknown operand")
                        plan["column"] = lookup[plan["column"].casefold()]
                    for f, token in zip(plan["filters"], rhs, strict=True):
                        old.insist(f["column"].casefold() in lookup, "unknown predicate column")
                        old.insist(
                            not (token.startswith('"') and str(f["value"]).casefold() in lookup),
                            "right-side original identifier",
                        )
                        f["column"] = lookup[f["column"].casefold()]
                    uid = split + "-" + str(i)
                    pool.append(
                        dict(
                            id=uid,
                            split=split,
                            db=db,
                            table=inf["table"],
                            source=key,
                            question=q["question"],
                            sql=q["query"],
                            plan=plan,
                        )
                    )
                    rejects["eligible"] += 1
                except old.Skip as exc:
                    rejects[str(exc)] += 1
    scalar = choose(pool, 80, "primary")
    count = [q for q in pool if q["plan"]["op"] in ("countRows", "countNonNull", "countDistinct")]
    weight = choose([q for q in count if q["plan"]["op"] != "countDistinct"], 80, "row-grain") + choose(
        [q for q in count if q["plan"]["op"] == "countDistinct"], 80, "entity-grain"
    )
    picked = {q["id"]: q for q in scalar + weight}
    files = [Path(__file__), Path(adapter.__file__), Path(grain.__file__), HERE / "protocol.md"]
    study.write_once(
        OUT / "selection.json",
        dict(
            upstream=old.SHA,
            excludedDBs=sorted(seen),
            counts=rejects,
            scalar=[q["id"] for q in scalar],
            grain=[q["id"] for q in weight],
            questions=picked,
            sources={q["source"]: infos[q["source"]] for q in picked.values()},
            seal={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files},
        ),
    )
    print(
        "Frozen",
        len(scalar),
        len(weight),
        len(picked),
        len(set(q["db"] for q in picked.values())),
        dict(rejects),
        flush=True,
    )


if __name__ == "__main__":
    main()
