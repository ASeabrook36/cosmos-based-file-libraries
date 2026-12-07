"""Hold issuer scope fixed while comparing filing-year and printed row-year evidence."""
import argparse
import gzip
import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from time import perf_counter,sleep

import numpy as np
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, policy, search as base
from demo.library_transfer.financial_pdf_rows import index, search as rows
from demo.library_transfer.financial_pdf_rows.answerability import years
from demo.library_transfer.reader.engine import terms
from . import certify

OUT=certify.OUT
VARIANTS=("issuerOnly","filingYear","printedYear")


def ranked(db,q,eligible):
    qwords=rows.content_words(q);words=terms(q)[:55]
    if not words:return []
    expr=" OR ".join('"'+w.replace('"','""')+'"' for w in words)
    sql="select c.* from item cross join coords as c on c.id=item.rowid where item match ?"
    pars=[expr]
    if eligible is not None:
        sql+=" and c.doc in ("+",".join("?" for _ in eligible)+")";pars.extend(eligible)
    sql+=" order by rank limit 480";out=[]
    for j,v in enumerate(db.execute(sql,pars),1):
        row=rows.get_row(v)
        if rows.eligibility(row,qwords):
            row["rank"]=j;out.append(row)
    return out


def unique_pages(ordered):
    seen=set();out=[]
    for row in ordered:
        addr=row["d"],row["p"]
        if addr not in seen:seen.add(addr);out.append(row)
    return out


def freeze():
    return study.write_once(OUT/"reader-lock.json",dict(code=study.filehash(Path(__file__)),protocol=study.filehash(certify.HERE/"protocol.md"),
        geometry=study.filehash(Path(certify.__file__)),rows=study.filehash(index.OUT/"reader-lock.json"),
        sourcePolicy=study.filehash(Path(policy.__file__)),questionYears=study.filehash(Path(__file__).parents[1]/"answerability.py"),
        selection=study.filehash(index.OUT/"selection-lock.json")))


def run(kind):
    freeze()
    while not (OUT/"assignments.json").exists() or any(not(prepare.OUT/f"{kind}-search-{w}.json").exists() for w in (190,425)):sleep(10)
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);cells=sqlite3.connect(f"file:{certify.DB}?mode=ro",uri=True)
    assert study.filehash(certify.DB)==study.read(OUT/"assignments.json")["sha256"]
    @lru_cache(maxsize=15000)
    def certified(uid):
        v=cells.execute("select payload from cells where row=?",(uid,)).fetchone()
        return json.loads(v[0]) if v else []
    readers={w:base.Search(w,True) for w in (190,425)};docs=readers[190].docs
    qs=study.read(index.OUT/"questions.json");seals={w:study.read(prepare.OUT/f"{kind}-search-{w}.json")["receipts"] for w in readers}
    dest=OUT/kind;dest.mkdir(exist_ok=True);receipts={}
    for q in qs:
        key=q["id"];f=dest/(key+".json.gz")
        if not f.exists():
            ask=q["question"];scope,t=policy.resolve(ask,docs,"primary");other,to=policy.resolve(ask,docs,"anyYear");need=years(ask)
            views={};times={}
            for width,reader in readers.items():
                directory=prepare.TEMP/f"{kind}-rank-v2-{width}";prior=directory/(key+".json.gz");assert study.filehash(prior)==seals[width][key]
                original=json.loads(gzip.decompress(prior.read_bytes()));order=np.load(directory/(key+".npy"),allow_pickle=False)
                scores=np.empty_like(order);scores[order]=np.arange(len(order)-1,-1,-1)
                fullNear=reader.pack(order,scores,True);assert json.loads(json.dumps(fullNear))=={k:original["views"]["near"][k] for k in ("tokens","blocks")}
                restricted=order if scope is None else order[np.isin(reader.coords[order,0],scope)]
                for near in (False,True):
                    tm=perf_counter();v=reader.pack(restricted,scores,near)
                    name="issuer"+("Near" if near else "Flat")+str(width);views[name]=v;times[name]=1000*(perf_counter()-tm)
                if width==190:
                    scoped_order=restricted
                    assert json.loads(json.dumps(views["issuerFlat190"]))=={k:original["views"]["primary"][k] for k in ("tokens","blocks")}
            tm=perf_counter();first=ranked(db,ask,scope);times["issuerLookupMS"]=1000*(perf_counter()-tm)
            tm=perf_counter();second=first if scope==other else ranked(db,ask,other);times["filingLookupExtraMS"]=1000*(perf_counter()-tm)
            tm=perf_counter()
            def tier(row):
                ys={c["year"] for c in certified(row["id"])}
                return 0 if need and need<=ys else 1 if need&ys else 2
            third=sorted(first,key=tier) if need else first
            times["printedSortMS"]=1000*(perf_counter()-tm)
            traces={}
            for name,rank in zip(VARIANTS,(first,second,third)):
                tm=perf_counter();candidates=unique_pages(rank)
                v,seeds,unmatched=rows.paired(readers[190],scoped_order,candidates,views["issuerFlat190"])
                for tag,packet in zip(("headers","nearby"),v):views[name+"-"+tag]=packet
                for r in seeds:r["certifiedRequestedCells"]=[c for c in certified(r["row"]) if c["year"] in need]
                traces[name]=dict(seeds=seeds,unmatched=unmatched,firstStage=[[r["d"],r["p"],r["id"],r["rank"]] for r in candidates[:10]],
                                  candidateRows=len(rank),certifiedCandidateRows=sum(tier(r)<2 for r in rank))
                times[name+"BothPackMS"]=1000*(perf_counter()-tm)
            obj=dict(id=key,years=sorted(need),issuerScope=t,filingYearScope=to,views=views,trace=traces,times=times)
            f.write_bytes(gzip.compress(json.dumps(obj,separators=(",",":")).encode(),mtime=0))
        receipts[key]=study.filehash(f)
    assert len(receipts)==138
    study.write_once(OUT/(kind+"-search.json"),dict(kind=kind,receipts=receipts,reader=study.filehash(OUT/"reader-lock.json"),
        geometry=study.filehash(OUT/"assignments.json")))
    for r in readers.values():r.db.close()
    db.close();cells.close();print("Sealed",kind,len(receipts),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("kind",choices=["freeze","bm25","hybrid"]);kind=parser.parse_args().kind
    if kind=="freeze":freeze()
    else:run(kind)
