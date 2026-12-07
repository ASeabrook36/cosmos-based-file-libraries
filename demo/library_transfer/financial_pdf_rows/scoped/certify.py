"""Derive an original physical year-to-cell mapping from independently aligned adjacent rows."""
from functools import lru_cache
from pathlib import Path
import json
import sqlite3
from time import perf_counter
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, index as filing
from demo.library_transfer.financial_pdf_rows import index, physical

HERE=Path(__file__).parent
OUT=index.OUT/"scoped"
DB=index.BASE/"scoped-assignments-v1.sqlite"


def values(line):
    return [f for f in line.fields[1:] if physical.NUM.fullmatch(f[0])]


def certify(ls,n,ctx):
    if "header" not in ctx:return []
    h=ls[ctx["header"][0]]
    if h.n>=n:return []
    dates=list(physical.YEAR.finditer(h.text));ys=[int(m[0]) for m in dates]
    vals=values(ls[n]);ends=[v.end() for v in vals]
    if len(dates)<2 or len(dates)!=len(ends) or len(ys)!=len(set(ys)):return []
    if ys!=sorted(ys) and ys!=sorted(ys,reverse=True):return []
    for i,(date,value) in enumerate(zip(dates,vals)):
        distance=abs(date.end()-value.end())
        if distance>12 or any(abs(date.end()-edge)<=distance for k,edge in enumerate(ends) if k!=i):return []
        if any(abs(other.end()-value.end())<=distance for k,other in enumerate(dates) if k!=i):return []
    agree=0
    for peer in ls[max(h.n+1,n-4):n+5]:
        if peer.n==n or not physical.candidate(peer):continue
        cols=values(peer)
        if len(cols)==len(vals) and max(abs(a.end()-b.end()) for a,b in zip(cols,vals))<=7:agree+=1
    if agree<2:return []
    u=ls[ctx["unit"][0]] if "unit" in ctx else None
    return [dict(year=y,yearRange=[h.lo+d.start(),h.lo+d.end()],valueRange=[ls[n].lo+v.start(),ls[n].lo+v.end()],
                 value=v[0],sourceUnit=[u.lo,u.hi] if u else None,
                 unitCheck=("explicit percentage versus group scale" if "%" in v[0] and u and physical.UNIT.search(u.text)
                             else "explicit percentage" if "%" in v[0] else "printed scale, relevance unverified" if u else "no printed scale"),
                 corroboratingRows=agree) for y,d,v in zip(ys,dates,vals)]


def build():
    OUT.mkdir(exist_ok=True)
    src=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);db=sqlite3.connect(DB)
    db.executescript("create table if not exists cells(row integer primary key, payload text);create table if not exists done(doc integer primary key,secs real);")
    docs=study.read(prepare.OUT/"documents.json")
    for i,d in enumerate(docs):
        if db.execute("select 1 from done where doc=?",(i,)).fetchone():continue
        start=perf_counter();pages=filing.pages(d["gitBlob"]);last=None;batch=[]
        for uid,p,n,ctx in src.execute("select id,page,line,context from coords where doc=? order by page,line",(i,)):
            if p!=last:ls=physical.lines(pages[p]);last=p
            cells=certify(ls,n,json.loads(ctx))
            if cells:
                for cell in cells:
                    a,b=cell["yearRange"];c,e=cell["valueRange"]
                    assert pages[p][a:b]==str(cell["year"]) and pages[p][c:e]==cell["value"]
                batch.append((uid,json.dumps(cells,separators=(",",":"))))
        with db:
            db.executemany("insert into cells values(?,?)",batch)
            db.execute("insert into done values(?,?)",(i,perf_counter()-start))
    n,seconds=db.execute("select count(*),sum(secs) from done").fetchone();cnt=db.execute("select count(*) from cells").fetchone()[0]
    assert n==len(docs);db.close();src.close()
    study.write_once(OUT/"assignments.json",dict(files=n,rows=cnt,seconds=seconds,bytes=DB.stat().st_size,
        sha256=study.filehash(DB),code=study.filehash(Path(__file__)),source=study.filehash(index.OUT/"index.json")))
    print("Sealed",n,cnt,round(seconds,2),flush=True)

if __name__=="__main__":build()
