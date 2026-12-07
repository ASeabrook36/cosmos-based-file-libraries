"""Build a source-only SQLite row index from verified complete public PDF revisions."""
import json
import sqlite3
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import index as filing, prepare
from . import physical

HERE=Path(__file__).parent
OUT=study.RECORDS/"financial-pdf-rows"
BASE=prepare.TEMP/"physical-row-v1"
DB=BASE/"rows.sqlite"


def select():
    neutral=study.read(prepare.OUT/"questions.json"); excluded=study.read(prepare.OUT/"source-validation-reserve.json")["ids"]
    eligible=[q for q in neutral if q["id"] not in set(excluded)]
    assert len(eligible)==138 and len(set(excluded))==12
    study.write_once(OUT/"questions.json",eligible)
    study.write_once(OUT/"selection-lock.json",dict(protocol=study.filehash(HERE/"protocol.md"),questions=study.filehash(OUT/"questions.json"),
        physical=study.filehash(HERE/"physical.py"),builder=study.filehash(Path(__file__)),source=study.filehash(prepare.OUT/"source-audit.json"),
        corpus=study.filehash(prepare.OUT/"documents.json"),retained=138,sourceAuditExcluded=excluded))


def build():
    select()
    docs=study.read(prepare.OUT/"documents.json");seal=study.filehash(OUT/"selection-lock.json")
    BASE.mkdir(exist_ok=True)
    db=sqlite3.connect(DB)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS guard(seal TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS files(doc INTEGER PRIMARY KEY, pages INTEGER, with_rows INTEGER, rows INTEGER, headers INTEGER, units INTEGER, seconds REAL);
        CREATE TABLE IF NOT EXISTS coords(id INTEGER PRIMARY KEY,doc INTEGER,page INTEGER,a INTEGER,b INTEGER,line INTEGER,label TEXT,context TEXT);
        CREATE INDEX IF NOT EXISTS bypage ON coords(doc,page);
        CREATE VIRTUAL TABLE IF NOT EXISTS item USING fts5(body, tokenize='porter unicode61');
    """)
    if not db.execute("select 1 from guard").fetchone():
        db.execute("insert into guard values (?)",(seal,));db.commit()
    assert db.execute("select seal from guard").fetchall()==[(seal,)]
    for i,d in enumerate(docs):
        if db.execute("select 1 from files where doc=?",(i,)).fetchone():continue
        start=perf_counter();physical_pages=filing.pages(d["gitBlob"]);data=[];bodies=[];with_rows=headers=units=0
        prefix=filing.title(d)
        for pg,s in enumerate(physical_pages):
            rows=physical.parse(s);with_rows+=bool(rows)
            for r in rows:
                ctx=r["context"];a,b=r["start"],r["end"]
                assert r["label"] in s[a:b] and all(0<=lo<hi<=a for _,lo,hi in ctx.values())
                parts=[s[lo:hi] for _,lo,hi in ctx.values()]
                data.append((i,pg,a,b,r["line"],r["label"],json.dumps(ctx,separators=(",",":"))))
                bodies.append(prefix+"\n"+" ".join((" ".join(parts)+" "+s[a:b]).split()))
                headers+="header" in ctx;units+="unit" in ctx
        with db:
            first=db.execute("select coalesce(max(id),0)+1 from coords").fetchone()[0]
            db.executemany("insert into coords values (?,?,?,?,?,?,?,?)",((j,*r) for j,r in enumerate(data, first)))
            db.executemany("insert into item(rowid,body) values (?,?)",enumerate(bodies,first))
            db.execute("insert into files values (?,?,?,?,?,?,?)",(i,len(physical_pages),with_rows,len(data),headers,units,perf_counter()-start))
        if not i%30:print(i,len(docs),"files processed",flush=True)
    total=db.execute("select count(*), sum(pages),sum(with_rows),sum(rows),sum(headers),sum(units),sum(seconds) from files").fetchone()
    assert total[0]==len(docs) and total[3]==db.execute("select count(*) from coords").fetchone()[0]
    db.close()
    study.write_once(OUT/"index.json",dict(files=total[0],pages=total[1],pagesWithRows=total[2],rows=total[3],rowsWithHeader=total[4],
                     rowsWithUnits=total[5],seconds=total[6],bytes=DB.stat().st_size,
                     sha256=study.filehash(DB),source=seal))
    print("Complete",total,flush=True)


if __name__=="__main__":
    build()
