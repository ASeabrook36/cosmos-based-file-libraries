"""Build whole, source-addressed original table libraries. Keep the publisher keys outside the reader."""
import csv
import io
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import prepare as native
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_scalar_semantics import selection as sem
from demo.library_transfer.sql_table_transfer import prepare as sql
from demo.library_transfer.verified_table_ops import select as wtq

OUT = study.RECORDS / "mixed-operations"
GROUPS = ("natural", "quantity_wording")
SENSITIVE = re.compile(r"\b(?:email|telephone|social.security|e.mail|cell.phone|password|home.address|SSN)\b", re.I)
SEED = "mixed-operations/public-tables/20261207/v1"


def key(kind, value):
    return sql.digest(SEED + "/" + kind + "/" + str(value))


def clean(text):
    return not (sem.UNSAFE.search(text) or wtq.UNSUITABLE.search(text) or SENSITIVE.search(text))


def load_wtq():
    seen = set(wtq.history.history()["titles"])
    prompts = set(wtq.history.history()["claims"])
    contexts = set()
    for panel in "AB":
        for stage, ck in ((native.OUT, "context"), (wtq.OUT, "releaseContext")):
            for r in study.read(stage / panel / "documents.json"):
                contexts.add(r[ck])
                seen.add(wtq.prior.title(r["title"]))
            prompts.update(wtq.prior.norm(r["question"]) for r in study.read(stage / panel / "questions.json"))
        seen.update(wtq.prior.title(r["title"]) for r in study.read(wtq.history.OUT / panel / "library.json"))
    questions, sources, accepted = [], {}, {}
    with ZipFile(wtq.ZIP) as z:
        qp = wtq.PREFIX + "data/pristine-unseen-tables.tsv"
        for r in csv.DictReader(io.StringIO(z.read(qp).decode()), delimiter="\t"):
            c, q = r["context"], r["utterance"]
            if c in contexts or wtq.prior.norm(q) in prompts or not clean(q):
                continue
            if c not in accepted:
                info = json.loads(z.read(wtq.PREFIX + c.replace("csv", "page").replace(".page", ".json")))
                title = info["title"]
                raw = z.read(wtq.PREFIX + c.removesuffix("csv") + "tsv")
                cells = [[wtq.decode(s) for s in line.split("\t")] for line in raw.decode().splitlines()]
                ok = (wtq.prior.title(title) not in seen and clean(title + "\n" + raw.decode()) and
                      1 < len(cells) <= 1001 and 1 <= len(cells[0]) <= 32 and
                      all(len(row) == len(cells[0]) for row in cells) and len(raw) <= 350000)
                accepted[c] = ok
                if ok:
                    sid = "wtq-" + key("source", c)[:12]
                    sources[c] = dict(id=sid, title=title, revision=sql.digest(raw), columns=cells[0], rows=cells[1:],
                                      origin=dict(archive=wtq.COMMIT, member=c.removesuffix("csv") + "tsv"),
                                      address="R1C1 = printed header; R2C1 = first printed data cell; one-based display.",
                                      rowIds=list(range(2, len(cells) + 1)))
            if accepted[c]:
                questions.append(dict(original=r["id"], source=c, question=q, publisher=r))
    return questions, sources


def sqlite_cells(z, member, table, db, known):
    if member not in known:
        known[member] = sql.cache_db(z, member)
    path = known[member]
    with closing(sql.connect(path)) as cx:
        cols = [r[1] for r in cx.execute(f"PRAGMA table_info({sql.quote(table)})")]
        if not cols or len(cols) > 32 or "rowid" in {s.casefold() for s in cols}:
            return None
        if not clean(" ".join([db, table, *cols]).replace("_", " ")):
            return None
        n = cx.execute(f"SELECT count(*) FROM {sql.quote(table)}").fetchone()[0]
        if not 1 <= n <= 1000:
            return None
        rows = cx.execute(f"SELECT rowid, * FROM {sql.quote(table)} ORDER BY rowid").fetchall()
        if any(type(v) not in (str, int, float, type(None)) for row in rows for v in row):
            return None
        if len(sql.compact(rows).encode()) > 350000 or not clean(sql.compact(rows)):
            return None
        sid = "spider-" + key("source", member + "#" + table)[:12]
        return dict(id=sid,title=db+" / "+table,revision=study.filehash(path),columns=cols,rows=[r[1:] for r in rows],
                    origin=dict(archive=sql.SHA,member=member,database=db,table=table),
                    address="R1C1 = schema column 1; R2C1 = first original row by SQLite rowid; rowIds maps each data row to original SQLite rowid. JSON null is SQL NULL.",
                    rowIds=[r[0] for r in rows])


def load_sql():
    # Exclude every source DB scored by the two preceding Spider studies, across all splits.
    seen = {s["db"] for f in [sql.OUT,sem.OUT] for s in study.read(f/"selection.json")["sources"].values()}
    source, questions, paths = {}, [], {}
    with ZipFile(sql.ARCHIVE) as z:
        for split in ("test","dev","train_spider"):
            qp="spider_data/"+split+".json"
            schema={d["db_id"]:d for d in json.loads(z.read("spider_data/"+("test_" if split=="test" else "")+"tables.json"))}
            for i,r in enumerate(json.loads(z.read(qp))):
                db=r["db_id"]; ast=r["sql"]; units=ast["from"]["table_units"]
                if db in seen or sem.reject(r) or not clean(db+" "+r["question"]+" "+r["query"]):
                    continue
                if len(units)!=1 or units[0][0]!="table_unit" or len(ast["select"][1])!=1:
                    continue
                if len(re.findall(r"\bselect\b",r["query"],re.I))!=1:
                    continue
                member=sql.original(split,db); table=schema[db]["table_names_original"][units[0][1]]
                ident=member+"#"+table
                if ident not in source:
                    source[ident]=sqlite_cells(z, member, table, db, paths)
                if source[ident]:
                    questions.append(dict(original=split+"-"+str(i),source=ident,question=r["question"],publisher=r))
    return questions,{k:v for k,v in source.items() if v}


def choose(pool,sources,panel):
    used=set(); titles=set(); selection=[]
    for g in GROUPS:
        n=0
        for q in sorted(pool,key=lambda q:key(panel+g,q["original"])):
            k=q["source"]; title=sources[k]["title"].casefold()
            if k in used or title in titles or (g==GROUPS[1] and not wtq.QUANTITY.search(q["question"])):
                continue
            used.add(k);titles.add(title);selection.append((g,q));n+=1
            if n==4:break
        assert n==4, (panel,g,n)
    for k in sorted(sources,key=lambda s:key(panel+"distractor",s)):
        if k not in used and sources[k]["title"].casefold() not in titles:
            used.add(k); titles.add(sources[k]["title"].casefold())
        if len(used)==12: break
    assert len(used)==12
    return selection, [sources[k] for k in sorted(used,key=lambda s:key(panel+"library",s))]


def execute_native_reference(src, stmt):
    path=sql.CACHE/"spider-sql-transfer"/src["origin"]["member"]
    assert study.filehash(path)==src["revision"]
    with closing(sql.connect(path)) as cx:
        referenced=set()
        def authorize(action, a, b, d, cause):
            if action==sqlite3.SQLITE_READ and a:
                referenced.add(a.casefold())
            return sqlite3.SQLITE_OK if action in (sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_FUNCTION) else sqlite3.SQLITE_DENY
        cx.set_authorizer(authorize)
        vals=cx.execute(stmt).fetchall()
        assert referenced=={src["origin"]["table"].casefold()} and all(len(v)==1 for v in vals)
    return [v[0] for v in vals]


def run():
    digests={}
    for panel,loader in (("A",load_wtq),("B",load_sql)):
        pool,available=loader();picked,sources=choose(pool,available,panel)
        base=OUT/panel/"table"; neutral=[]; gold={}
        protocol=Path(__file__).parent/"table-protocol.md"
        lock={"code":study.filehash(Path(__file__)),"protocol":study.filehash(protocol),
              "sourcePool":len(available),"questionPool":len(pool),"selected":[[g,q["original"],q["source"]] for g,q in picked],
              "library":[[s["id"],s["revision"]] for s in sources]}
        study.write_once(base/"prescore-selection.json",lock)
        for g,q in picked:
            uid="table-"+panel.lower()+"-"+key("question",q["original"])[:12]
            neutral.append(dict(id=uid,question=q["question"],stratum=g))
            src=available[q["source"]]
            if panel=="A":
                vals=[wtq.decode(s) for s in q["publisher"]["targetValue"].split("|")]
                evidence=dict(releaseId=q["original"])
            else:
                stmt=q["publisher"]["query"];vals=execute_native_reference(src,stmt)
                evidence=dict(releaseId=q["original"],sql=stmt)
            gold[uid]=dict(source=src["id"],answers=vals,**evidence)
        for f,v in (("neutral.json",neutral),("sources.json",sources),("gold.json",gold)):
            study.write_once(base/f,v)
        digests[panel]=dict(files={p.name:study.filehash(p) for p in sorted(base.glob("*.json"))},
            libraryTables=len(sources), answeringTables=len(picked), rowCounts=[len(s["rows"]) for s in sources],
            approximateFullTableTokens=[tokens(sql.compact([s["columns"],*s["rows"]])) for s in sources],
            publisherQuestionCount=len(pool),publisherTableCount=len(available))
    study.write_once(OUT/"table-selection.json",dict(seed=SEED,releaseA=wtq.COMMIT,archiveA=study.filehash(wtq.ZIP),
             archiveB=sql.SHA,scope="original wording; file identity withheld",panels=digests))


if __name__=="__main__":run()
