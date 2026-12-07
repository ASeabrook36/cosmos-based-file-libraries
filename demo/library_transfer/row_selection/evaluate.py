"""Measure source-equivalent bounded projection coverage on locked released questions."""

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_scalar_semantics import adapter as scalar
from demo.library_transfer.sql_scalar_semantics import selection as scalar_parser
from demo.library_transfer.sql_table_transfer import prepare as sql
from . import selection as s

TOKEN = re.compile(
    r"""\s*(?:(?P<n>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)|(?P<id>[A-Za-z_][\w$]*)|(?P<dq>"(?:""|[^"])*")|(?P<sq>'(?:''|[^'])*')|(?P<bt>`[^`]*`|\[[^\]]*\])|(?P<op><>|!=|<=|>=|==|[=<>.*,();]))"""
)
CMP = {"=": "eq", "==": "eq", "<>": "ne", "!=": "ne", "<": "lt", "<=": "lte", ">": "gt", ">=": "gte"}
ALLOW_FUNCTION = {
    "min",
    "max",
    "count",
    "avg",
    "sum",
    "abs",
    "round",
    "length",
    "lower",
    "upper",
    "like",
    "substr",
    "substring",
    "strftime",
    "date",
    "datetime",
    "cast",
    "coalesce",
    "ifnull",
    "nullif",
    "trim",
    "instr",
    "group_concat",
    "replace",
    "total",
}
LIMITS = (900, 1900, 5000)


class Refuse(ValueError):
    pass


def insist(condition, reason):
    if not condition:
        raise Refuse(reason)


def lex(text):
    rest = text.strip()
    ts = []
    while rest:
        m = TOKEN.match(rest)
        insist(m, "unsupported SQL token")
        ts.append((m.lastgroup, m[m.lastgroup]))
        rest = rest[m.end() :]
    if ts and ts[-1] == ("op", ";"):
        ts.pop()
    return ts


class Parsed:
    def __init__(self, statement, schema):
        self.ts = lex(statement)
        self.i = 0
        self.schema = {x.casefold(): (x, cols) for x, cols in schema.items()}
        self.expect("select")
        distinct = self.take("distinct")
        first = self.i
        while self.i < len(self.ts) and self.peek() != "from":
            self.i += 1
        self.expect("from")
        self.table = self.ident()
        insist(self.table.casefold() in self.schema, "unknown original source")
        self.table, cols = self.schema[self.table.casefold()]
        self.cols = {x.casefold(): i for i, x in enumerate(cols)}
        self.names = {self.table.casefold()}
        if self.take("as"):
            self.names.add(self.ident().casefold())
        elif (
            self.i < len(self.ts)
            and self.ts[self.i][0] in ("id", "dq", "bt")
            and self.peek()
            not in {
                "where",
                "order",
                "group",
                "limit",
                "join",
                "left",
                "right",
                "inner",
                "outer",
                "cross",
                "natural",
                "union",
                "intersect",
                "except",
                "having",
            }
        ):
            self.names.add(self.ident().casefold())
        rest = self.i
        self.i = first
        if self.take("*"):
            fields = list(range(len(cols)))
        else:
            fields = [self.field()]
            while self.take(","):
                fields.append(self.field())
        self.expect("from")
        self.i = rest
        plan = dict(select=fields)
        if distinct:
            plan["distinct"] = True
        if self.take("where"):
            node = self.disjunction()
            groups = node[1:] if node[0] == "and" else [node]
            ands = []
            ors = []
            for g in groups:
                if g[0] == "or":
                    insist(not ors and all(v[0] == "pred" for v in g[1:]), "predicate outside one OR group")
                    ors = [v[1] for v in g[1:]]
                else:
                    insist(g[0] == "pred", "unsupported predicate shape")
                    ands.append(g[1])
            if ands:
                plan["filters"] = ands
            if ors:
                plan["anyFilters"] = ors
        if self.take("order"):
            self.expect("by")
            order = []
            while True:
                f = self.field()
                desc = self.take("desc")
                if not desc:
                    self.take("asc")
                order.append(dict(column=f, descending=desc))
                if not self.take(","):
                    break
            plan["order"] = order
        if self.take("limit"):
            kind, v = self.one()
            insist(kind == "n" and v.isdigit(), "integer LIMIT required")
            plan["limit"] = int(v)
        insist(self.i == len(self.ts), "unsupported SQL clause")
        self.plan = plan

    def one(self):
        insist(self.i < len(self.ts), "incomplete SQL")
        v = self.ts[self.i]
        self.i += 1
        return v

    def peek(self):
        if self.i < len(self.ts) and self.ts[self.i][0] in ("id", "op"):
            return self.ts[self.i][1].casefold()
        return ""

    def take(self, x):
        if self.peek() == x:
            self.i += 1
            return True
        return False

    def expect(self, x):
        insist(self.take(x), "expected " + x)

    def ident(self):
        k, v = self.one()
        insist(k in ("id", "dq", "bt"), "expected original field or table")
        return v if k == "id" else v[1:-1].replace(v[0] * 2, v[0])

    def field(self):
        col = self.ident().casefold()
        if self.take("."):
            insist(col in self.names, "reference to another table")
            col = self.ident().casefold()
        insist(col in self.cols, "computed or unknown source field")
        return self.cols[col]

    def condition(self):
        if self.take("("):
            v = self.disjunction()
            self.expect(")")
            return v
        col = self.field()
        if self.take("is"):
            op = "not_null" if self.take("not") else "is_null"
            self.expect("null")
            value = None
        else:
            _, v = self.one()
            insist(v in CMP, "unsupported source comparison")
            op = CMP[v]
            kind, val = self.one()
            if kind == "n":
                value = float(val) if any(x in val for x in ".eE") else int(val)
            elif kind in ("dq", "sq"):
                value = val[1:-1].replace(val[0] * 2, val[0])
                insist(kind != "dq" or value.casefold() not in self.cols, "field-to-field comparison")
            else:
                raise Refuse("nonliteral or SQL NULL comparison")
        return ("pred", dict(column=col, operator=op, value=value))

    def join(self, word, descend):
        a = descend()
        items = [a]
        while self.take(word):
            items.append(descend())
        if len(items) == 1:
            return a
        return (word, *[child for n in items for child in (n[1:] if n[0] == word else [n])])

    def conjunction(self):
        return self.join("and", self.condition)

    def disjunction(self):
        return self.join("or", self.conjunction)


def database_path(name, info):
    return (
        sql.CACHE / "spider-sql-transfer" / info["member"]
        if info["corpus"] == "Spider"
        else s.fetch.CACHE / (name + ".sqlite")
    )


def schema(cx):
    names = [v[0] for v in cx.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {n: [r[1] for r in cx.execute("PRAGMA table_info(" + sql.quote(n) + ")")] for n in names}


def scalar_plan(q, schemas):
    try:
        table, plan, literals = scalar_parser.parse(q)
        real = next(x for x in schemas if x.casefold() == table.casefold())
        cols = {x.casefold(): i for i, x in enumerate(schemas[real])}
        if "column" in plan:
            plan["column"] = cols[plan["column"].casefold()]
        for f, lit in zip(plan["filters"], literals, strict=True):
            if lit.startswith('"') and str(f["value"]).casefold() in cols:
                return None
            f["column"] = cols[f["column"].casefold()]
        return real, plan
    except (sql.Skip, KeyError, StopIteration, ValueError):
        return None


def shape(plan):
    return " ".join(k for k in ["distinct", "filters", "anyFilters", "order", "limit"] if k in plan) + (
        " multiple" if len(plan["select"]) > 1 else " single"
    )


def reserve(rows, corpus):
    translated = [r for r in rows if r["corpus"] == corpus and r.get("plan")]
    ranks = {r["id"]: sql.digest(s.SEED + "/plan/" + r["id"]) for r in translated}
    selected = []
    tabs = Counter()
    shapes = Counter()
    while len(selected) < min(12, len(translated)):
        r = min(
            (r for r in translated if r["id"] not in selected),
            key=lambda r: (
                tabs[r["db"], r["table"]] > 0,
                shapes[shape(r["plan"])],
                tabs[r["db"], r["table"]],
                ranks[r["id"]],
            ),
        )
        selected.append(r["id"])
        tabs[r["db"], r["table"]] += 1
        shapes[shape(r["plan"])] += 1
    return selected


def programs():
    f = s.OUT / "selection.json"
    sel = study.read(f)
    rows = []
    for db, inf in sel["databaseRevisions"].items():
        path = database_path(db, inf)
        assert study.filehash(path) == inf["sha256"]
        with closing(sql.connect(path)) as cx:
            schemas = schema(cx)
        for q in (v for v in sel["rows"] if v["db"] == db):
            r = {k: q[k] for k in ("id", "db", "corpus")}
            try:
                x = Parsed(q["query"], schemas)
                r.update(table=x.table, plan=x.plan)
            except Refuse as e:
                r["refusal"] = str(e)
            sp = scalar_plan(q["query"], schemas)
            if sp:
                r.update(scalarTable=sp[0], scalar=sp[1])
            rows.append(r)
    res = {k: reserve(rows, k) for k in ("Spider", "KaggleDBQA")}
    aud = {
        k: sorted([r["id"] for r in rows if r["corpus"] == k], key=lambda i: sql.digest(s.SEED + "/human/" + i))[:6]
        for k in res
    }
    study.write_once(
        s.OUT / "programs.json",
        dict(
            selection=study.filehash(f),
            translator=study.filehash(Path(__file__)),
            rows=rows,
            reservedPlanning=res,
            reservedAudit=aud,
        ),
    )
    print(
        "Frozen SQL shapes",
        [(k, sum(r.get("plan") is not None for r in rows if r["corpus"] == k), len(v)) for k, v in res.items()],
        flush=True,
    )


def original(cx, stmt, table=None, explain=False):
    observed = set()

    def allowed(c, x, y, db, cause):
        if c == sqlite3.SQLITE_READ:
            if table is not None and (x or "").casefold() != table.casefold():
                return sqlite3.SQLITE_DENY
            if x:
                observed.add(x)
            return sqlite3.SQLITE_OK
        if c == sqlite3.SQLITE_SELECT or (c == sqlite3.SQLITE_FUNCTION and str(y).casefold() in ALLOW_FUNCTION):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    cx.set_authorizer(allowed)
    try:
        cur = cx.execute(("EXPLAIN " if explain else "") + stmt)
        values = [] if explain else [list(r) for r in cur]
    finally:
        cx.set_authorizer(None)
    return observed, values


def table_size(cx, table, cols):
    # Bounded measurement: stop when the tokenizer's maximum bytes per token proves no complete view can fit.
    fields = sql.quote(table)
    width = max(len(v) for v in sql_tokens()._mergeable_ranks)
    content = [src_wire([table, cols])]
    bytes_seen = len(content[0].encode())
    for raw in cx.execute("SELECT * FROM " + fields):
        z = src_wire([wire(v) for v in raw])
        content.append(z)
        bytes_seen += len(z.encode()) + 1
        if bytes_seen > width * max(LIMITS):
            return None
    return tokens("\n".join(content))


def wire(v):
    if isinstance(v, bytes):
        return {"sqliteBlobHex": v.hex()}
    if isinstance(v, float) and not __import__("math").isfinite(v):
        return {"sqliteReal": "+Infinity" if v > 0 else "-Infinity"}
    return v


def src_wire(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sql_tokens():
    from demo.library_transfer.reader.engine import TOK

    return TOK


def self_test():
    schema_ = {"source": ["Name", "score", "cohort", "city"]}
    cx = sqlite3.connect(":memory:")
    cx.execute("CREATE TABLE source(Name TEXT,score INT,cohort TEXT,city TEXT)")
    cx.executemany(
        "INSERT INTO source VALUES(?,?,?,?)",
        [("a", 2, "x", "A"), ("b", 3, "x", "B"), ("a", None, "y", "B"), ("b", 3, "z", "C")],
    )
    from .adapter import execute

    valid = [
        'SELECT Name, score FROM source WHERE cohort = \'x\' AND (city = "A" OR city = "B") ORDER BY score DESC, Name LIMIT 2',
        "SELECT DISTINCT s.Name FROM source AS s WHERE score IS NOT NULL ORDER BY s.Name",
        "SELECT * FROM source WHERE (score >= 3 OR city IS NULL) AND cohort != 'y'",
        'SELECT "Name" FROM "source" WHERE score IS NULL LIMIT 0',
        "SELECT city FROM source WHERE score < +3 ORDER BY city",
    ]
    for stmt in valid:
        x = Parsed(stmt, schema_)
        _, wanted = original(cx, stmt, x.table)
        got = execute(cx, x.table, x.plan)
        assert got["supported"] and got["value"] == wanted, (stmt, got, wanted)
    for stmt in (
        'SELECT Name FROM source WHERE city LIKE "%A%"',
        'SELECT Name FROM source WHERE city = "Name"',
        'SELECT Name FROM source WHERE (score = 2 AND city = "A") OR city = "B"',
        "SELECT Name FROM source WHERE city = NULL",
        "SELECT Name FROM source ORDER BY 1",
        "SELECT count(*) FROM source",
        "SELECT s.Name FROM source s JOIN source r ON r.city = s.city",
        "SELECT Name FROM source LIMIT 1; DELETE FROM source",
        "SELECT score,1 FROM source",
    ):
        try:
            Parsed(stmt, schema_)
        except Refuse:
            pass
        else:
            raise AssertionError(stmt)
    cx.close()


def offline_audit():
    sel = study.read(s.OUT / "selection.json")
    sh = study.read(s.OUT / "programs.json")
    by = {q["id"]: q for q in sel["rows"]}
    rr = []
    for corpus, ids in sh["reservedAudit"].items():
        for uid in ids:
            q = by[uid]
            fp = database_path(q["db"], sel["databaseRevisions"][q["db"]])
            with closing(sql.connect(fp)) as cx:
                schemas = schema(cx)
                try:
                    tab, _ = original(cx, q["query"], explain=True)
                except sqlite3.Error:
                    tab = set()
            rr.append(
                dict(
                    id=uid,
                    corpus=corpus,
                    question=q["question"],
                    originalProgram=q["query"],
                    schema={k: v for k, v in schemas.items() if k in tab},
                )
            )
    rubric = "Compare the intent apparent from the original natural-language question and the unmodified published SELECT, using its real column names. Judge faithful, ambiguous, or conflicts. Flag tie, limit, unit, count grain and ordering ambiguities if material. You have no result values or retrieval outcomes."
    for corpus in sh["reservedAudit"]:
        deck = [r for r in rr if r["corpus"] == corpus]
        study.write_once(s.OUT / "question-audit" / (corpus + ".json"), dict(rubric=rubric, cases=deck))


def gather():
    from . import adapter

    sel = study.read(s.OUT / "selection.json")
    sh = study.read(s.OUT / "programs.json")
    assert sh["selection"] == study.filehash(s.OUT / "selection.json") and sh["translator"] == study.filehash(
        Path(__file__)
    )
    inputs = study.filehash(Path(adapter.__file__))
    qs = {q["id"]: q for q in sel["rows"]}
    body = []
    for db, inf in sel["databaseRevisions"].items():
        path = database_path(db, inf)
        assert study.filehash(path) == inf["sha256"]
        final = s.OUT / "databases" / (db + ".json")
        if final.exists():
            frozen = study.read(final)
            assert frozen["adapter"] == inputs and frozen["programs"] == study.filehash(s.OUT / "programs.json")
            body.extend(frozen["rows"])
            continue
        group = []
        sizes = {}
        with closing(sql.connect(path)) as cx, closing(sql.connect(path)) as replay:
            schemas = schema(cx)
            for r in (v for v in sh["rows"] if v["db"] == db):
                uid = r["id"]
                q = qs[uid]
                raw = q["query"]
                y = dict(
                    id=uid,
                    db=db,
                    corpus=r["corpus"],
                    planAccepted=bool(r.get("plan")),
                    scalarShape=bool(r.get("scalar")),
                    refusal=r.get("refusal"),
                    exact=False,
                    scalarExact=False,
                    reopened=False,
                )
                try:
                    tables, _ = original(cx, raw, explain=True)
                    y["readTables"] = sorted(tables)
                    if len(tables) == 1:
                        table = next(iter(tables))
                        if table not in sizes:
                            sizes[table] = table_size(cx, table, schemas[table])
                        y["wholeTableTokens"] = sizes[table]
                    if r.get("scalar"):
                        with closing(scalar.NativeTable.open(path, r["scalarTable"], expected=inf["sha256"])) as t:
                            proof = t.calculate(r["scalar"])
                            _, wanted = original(cx, raw, r["scalarTable"])
                            y["scalarExact"] = wanted == [[proof["answer"]]]
                    if r.get("plan"):
                        table = r["table"]
                        plan = r["plan"]
                        actual = adapter.execute(cx, table, plan)
                        y["allowed"] = actual["supported"]
                        y["tokenCount"] = tokens(adapter.render_result(actual))
                        assert y["tokenCount"] <= 700
                        if not actual["supported"]:
                            y["refusal"] = actual["reason"]
                        else:
                            table_names, ref = original(cx, raw, table)
                            assert {t.casefold() for t in table_names} == {table.casefold()}
                            ref = [[wire(v) for v in row] for row in ref]
                            y["goldRows"] = len(ref)
                            assert len(actual["value"]) <= 32
                            y["valueSHA"] = sql.digest(src_wire(actual["value"]))
                            y["referenceValueSHA"] = sql.digest(src_wire(ref))
                            bag = lambda rows: Counter(src_wire(row) for row in rows)
                            y["sameBag"] = bag(ref) == bag(actual["value"])
                            y["exact"] = ref == actual["value"] if plan.get("order") else y["sameBag"]
                            y["ordering"] = actual["receipt"]["ordering"]
                            y["matched"] = actual["receipt"]["matched"]
                            y["sourceReceiptSHA"] = actual["receipt"]["sha256"]
                            opened = adapter.reopen(replay, table, actual["receipt"], limit=1, token_cap=700)
                            y["reopened"] = opened["supported"] and opened["receipt"]["sha256"] == y["sourceReceiptSHA"]
                            if not y["reopened"]:
                                y["reopenIssue"] = opened.get("reason")
                            y["distinctRepresentative"] = bool(y["ordering"].get("distinctRepresentative"))
                            y["plan"] = plan
                except (sqlite3.Error, UnicodeError, ValueError, KeyError, OverflowError) as e:
                    y["exception"] = type(e).__name__ + ": " + str(e)[:180]
                group.append(y)
        study.write_once(
            final,
            dict(
                originalFileSHA=inf["sha256"],
                adapter=inputs,
                programs=study.filehash(s.OUT / "programs.json"),
                rows=group,
            ),
        )
        body.extend(group)
    assert len(qs) == len(body) == len({q["id"] for q in body})

    def summary(rows):
        flags = lambda field: sum(bool(r.get(field)) for r in rows)
        accepted = [v for v in rows if v.get("allowed")]
        exact = [v for v in rows if v.get("exact")]
        return dict(
            n=len(rows),
            dbs=len({r["db"] for r in rows}),
            previouslyScoredDBQuestions=sum(
                sel["databaseRevisions"][r["db"]]["previouslyTestedDatabase"] for r in rows
            ),
            projectionGrammar=flags("planAccepted"),
            projectionReturned=len(accepted),
            referenceAgrees=len(exact),
            reopenedAmongExact=sum(r["reopened"] for r in exact),
            scalarGrammar=flags("scalarShape"),
            scalarAgrees=flags("scalarExact"),
            either=sum(r["exact"] or r["scalarExact"] for r in rows),
            resultSizes=[
                len(accepted),
                sum(r.get("goldRows", 0) == 0 for r in accepted),
                round(mean(r["tokenCount"] for r in accepted), 1) if accepted else None,
            ],
            answersCutAtSortOrNoOrderTie=sum(bool(r.get("ordering", {}).get("limitBoundaryTie")) for r in accepted),
            completeTableByBudget={
                str(b): dict(
                    originalTableFits=sum(
                        r.get("wholeTableTokens") is not None and r["wholeTableTokens"] <= b for r in rows
                    ),
                    correctProjectionWithLargerTable=sum(
                        r.get("wholeTableTokens") is None or r["wholeTableTokens"] > b for r in exact
                    ),
                    correctProjectionWithTableThatFits=sum(
                        r.get("wholeTableTokens") is not None and r["wholeTableTokens"] <= b for r in exact
                    ),
                )
                for b in LIMITS
            },
            refused=Counter(
                r.get("refusal") or r.get("exception") or "original ordering, value or replay differed"
                for r in rows
                if not r["exact"]
            ),
            exceptions=Counter(r["exception"] for r in rows if "exception" in r),
        )

    groups = {k: summary([r for r in body if r["corpus"] == k]) for k in sh["reservedPlanning"]}
    reserves = {k: summary([r for r in body if r["id"] in v]) for k, v in sh["reservedPlanning"].items()}
    study.write_once(
        s.OUT / "results.json",
        dict(
            input=study.filehash(s.OUT / "programs.json"),
            adapter=inputs,
            counts=groups,
            reserved=reserves,
            checks={p.name: study.filehash(p) for p in sorted((s.OUT / "databases").glob("*.json"))},
            mismatches=[r for r in body if r.get("allowed") and not r["exact"]],
        ),
    )
    for name, gg in groups.items():
        print(name, gg, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "reserve", "score"))
    args = parser.parse_args()
    self_test()
    if args.action == "reserve":
        programs()
        offline_audit()
    elif args.action == "score":
        gather()
