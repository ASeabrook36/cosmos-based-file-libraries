"""Select by original source and public program shape, without executing any human query."""

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.operation import Table

HERE = Path(__file__).parent
OUT = study.RECORDS / "sql-table-transfer"
CACHE = Path("/private/tmp/library-public-bench")
ARCHIVE = CACHE / "spider_data.zip"
SHA = "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"
OPS = {1: "max", 2: "min", 3: "count", 4: "sum", 5: "avg"}
PRED = {2: "eq", 3: "gt", 4: "lt", 5: "gte", 6: "lte", 7: "neq"}


def digest(v):
    return hashlib.sha256(v if isinstance(v, bytes) else v.encode()).hexdigest()


def order(s):
    return digest("spider/source-transfer/1/" + s)


def compact(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class Skip(ValueError):
    pass


def insist(ok, reason):
    if not ok:
        raise Skip(reason)


def translate(ast, schema):
    frm = ast["from"]
    insist(len(frm["table_units"]) == 1 and frm["table_units"][0][0] == "table_unit" and not frm["conds"], "other sources or join")
    idx = frm["table_units"][0][1]
    insist(not any(ast[k] for k in ("groupBy", "having", "orderBy", "limit", "intersect", "union", "except")), "grouping, ordering, limit or set")
    distinct, fields = ast["select"]
    insist(not distinct and len(fields) == 1 and fields[0][0] in OPS, "not a single aggregate")
    opname = OPS[fields[0][0]]
    columns = [name for table, name in schema["column_names_original"] if table == idx]

    def col(val):
        unit, (agg, ci, uniq), second = val
        insist(unit == 0 and agg == 0 and second is None, "computed column")
        table, name = schema["column_names_original"][ci]
        insist(ci == 0 or idx == table, "other column source")
        return (None if ci == 0 else columns.index(name)), uniq, schema["column_types"][ci]

    c, uniq, kind = col(fields[0][1])
    if opname == "count":
        insist((c is None and not uniq) or (c is not None and uniq), "COUNT(column) or unsupported distinct")
        plan = {"op": "countRows"} if c is None else {"op": "countDistinct", "column": c}
    else:
        insist(c is not None and not uniq and kind == "number", "non-numeric or distinct operand")
        plan = {"op": opname, "column": c}
    where = ast["where"]
    insist(all(x == "and" for x in where[1::2]), "OR")
    filters = []
    for neg, op, val, lit, second in where[::2]:
        c, uniq, kind = col(val)
        insist(not neg and op in PRED and c is not None and not uniq, "unsupported predicate")
        insist(second is None and type(lit) in (str, int, float), "dynamic predicate")
        if type(lit) is str:
            insist(len(lit) >= 2 and lit[0] == lit[-1] and lit[0] in "'\"", "unquoted literal")
            lit = lit[1:-1]
        insist(op in (2, 7) or kind == "number", "nonnumeric comparison")
        filters.append({"column": c, "operator": PRED[op], "value": str(lit)})
    plan["filters"] = filters
    return schema["table_names_original"][idx], columns, plan


def original(scope, db):
    name = "test_database" if scope == "test" else "database"
    return f"spider_data/{name}/{db}/{db}.sqlite"


def cache_db(z, member):
    path = CACHE / "spider-sql-transfer" / member
    b = z.read(member)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b)
    assert study.filehash(path) == digest(b)
    return path


def quote(s):
    return '"' + s.replace('"', '""') + '"'


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db


def source(path, name, columns):
    with closing(connect(path)) as db:
        schema = [r[1] for r in db.execute(f"PRAGMA table_info({quote(name)})")]
        insist([s.casefold() for s in schema] == [s.casefold() for s in columns], "schema order mismatch")
        insist(0 < len(schema) <= 32 and "rowid" not in [s.casefold() for s in schema], "wide table or hidden rowid")
        count = db.execute(f"SELECT count(*) FROM {quote(name)}").fetchone()[0]
        insist(0 < count <= 25000, "empty or more than 25000 rows")
        try:
            raw = db.execute(f"SELECT rowid, * FROM {quote(name)} ORDER BY rowid").fetchall()
        except (sqlite3.Error, UnicodeError) as exc:
            raise Skip("unreadable source") from exc
    rowids = [r[0] for r in raw]
    insist(len(set(rowids)) == count, "nonunique rowid")
    assert len(raw) == count
    spans, lines, offsets, rows = {}, [], 0, []
    for idx, record in enumerate([schema, *[r[1:] for r in raw]]):
        line = []
        if idx:
            rows.append(["" if v is None else str(v) for v in record])
        for c, v in enumerate(record):
            insist(type(v) in (type(None), int, float, str), "binary cell")
            literal = compact(v)
            spans[idx, c] = offsets, offsets + len(literal)
            line.append(literal)
            offsets += 1 + len(literal)
        lines.append("\t".join(line))
    literal = "\n".join(lines) + "\n"
    table = Table(digest(literal), schema, rows, literal, spans)
    return table, rowids


def title(db, name):
    return db + "." + name


def prefix(table, doc):
    return f"[{doc}] {len(table.rows)} original rows. Columns in order: " + compact(table.head)


def full(table, doc):
    return prefix(table, doc) + f"\n\n[{doc}:L1-L{1+len(table.rows)}]\n" + table.literal


def choose(pool):
    groups = defaultdict(lambda: defaultdict(list))
    for q in sorted(pool, key=lambda q: order(q["id"])):
        groups[q["db"]][q["table"]].append(q)
    found, seen, used = [], set(), Counter()
    while len(found) < 24:
        changed = False
        for db in sorted(groups, key=order):
            options = sorted(groups[db], key=lambda t: (used[db, t], order(db + "/" + t)))
            for t in options:
                if used[db, t] >= 4:
                    continue
                qs = groups[db][t]
                while qs and (db, t, compact(qs[0]["plan"])) in seen:
                    qs.pop(0)
                if qs:
                    q = qs.pop(0)
                    seen.add((db, t, compact(q["plan"])))
                    found.append(q)
                    used[db, t] += 1
                    changed = True
                    break
            if len(found) == 24:
                break
        if not changed:
            break
    return found


def prepare():
    assert study.filehash(ARCHIVE) == SHA
    OUT.mkdir(exist_ok=True)
    rejects = defaultdict(Counter)
    schemas, infos, dbpaths, pool = {}, {}, {}, []
    with ZipFile(ARCHIVE) as z:
        for split in ("train_spider", "dev", "test"):
            panel = "test" if split == "test" else "development"
            schema_file = "test_tables" if split == "test" else "tables"
            if schema_file not in schemas:
                schemas[schema_file] = {s["db_id"]: s for s in json.loads(z.read(f"spider_data/{schema_file}.json"))}
            for i, q in enumerate(json.loads(z.read(f"spider_data/{split}.json"))):
                db = q["db_id"]
                rejects[panel]["screened"] += 1
                try:
                    name, cols, plan = translate(q["sql"], schemas[schema_file][db])
                    member = original(split, db)
                    key = member, name
                    if key not in infos:
                        if member not in dbpaths:
                            dbpaths[member] = cache_db(z, member)
                        path = dbpaths[member]
                        try:
                            table, ids = source(path, name, cols)
                            doc = title(db, name)
                            size = tokens(full(table, doc))
                            insist(size <= 160000, "over 160000 tokens")
                            infos[key] = dict(member=member, table=name, db=db, byteSHA=study.filehash(path), bytes=path.stat().st_size,
                                              sha=table.sha, columns=cols, rows=len(ids), rowidSHA=digest(compact(ids)), tokens=size)
                        except Skip as exc:
                            infos[key] = str(exc)
                    info = infos[key]
                    if isinstance(info, str):
                        raise Skip(info)
                    size = info["tokens"]
                    bin_ = "small" if size <= 900 else "medium" if size <= 5000 else "large"
                    pool.append(dict(id=split+"-"+str(i), panel=panel, db=db, table=name, member=member, question=q["question"],
                                     sql=q["query"], plan=plan, bin=bin_))
                    rejects[panel]["eligible "+bin_] += 1
                except Skip as exc:
                    rejects[panel][str(exc)] += 1
    locked = [q for panel in ("development", "test") for size in ("small", "medium", "large")
              for q in choose([r for r in pool if r["panel"] == panel and r["bin"] == size])]
    metadata = {q["member"]+"#"+q["table"]: infos[q["member"], q["table"]] for q in locked}
    study.write_once(OUT/"selection.json", dict(archive=SHA, sources=metadata, counts=rejects, selected=locked,
                    allEligibleTables=[info for info in infos.values() if isinstance(info,dict)],
                    eligibilitySource=study.filehash(Path(__file__)), protocol=study.filehash(HERE/"protocol.md")))
    print(dict(rejects), Counter((r["panel"],r["bin"]) for r in locked))


if __name__ == "__main__":
    prepare()
