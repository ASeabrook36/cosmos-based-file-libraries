"""Apply the locked printed-year ranking to original questions in an explicitly supplied source scope."""
import gzip
import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from time import perf_counter
import numpy as np
from demo.library_transfer.claim_evidence.reader import Packet,Span
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare as filing,search as base,policy
from demo.library_transfer.financial_pdf_rows import index,search as row
from demo.library_transfer.financial_pdf_rows.answerability import years
from demo.library_transfer.financial_pdf_rows.scoped import scan,certify
from demo.library_transfer.reader.engine import terms
from . import prepare

def page_rank(db,q,d,p):
    wanted=row.content_words(q);words=terms(q)[:55]
    if not words:return []
    expr=" OR ".join('"'+w.replace('"','""')+'"' for w in words)
    ql="select c.* from item cross join coords as c on c.id=item.rowid where item match ? and c.doc=? and c.page=? order by rank limit 480";found=[]
    for j,raw in enumerate(db.execute(ql,(expr,d,p)),1):
        v=row.get_row(raw)
        if row.eligibility(v,wanted):v["rank"]=j;found.append(v)
    return found

def page_near(reader,rank,scores,allowed):
    pk=Packet(reader.page_view)
    for j in rank[:base.DEPTH]:
        choices=[j];neighbors=[i for i in (j-1,j+1) if i in allowed]
        if neighbors:choices.append(max(neighbors,key=lambda k:scores[k]))
        for k in choices:
            d,p,a,b=map(int,reader.coords[k]);pk.add([Span((d,p),a,b)],base.CAP,trim=True)
        if pk.used>=base.CAP-2:break
    return dict(tokens=pk.used,blocks=pk.blocks)

def run():
    out=prepare.OUT
    study.write_once(out/"reader-lock.json",dict(code=study.filehash(Path(__file__)),selection=study.filehash(out/"selection.json"),
        original=study.filehash(scan.OUT/"reader-lock.json"),geometry=study.filehash(scan.OUT/"assignments.json")))
    dest=out/"bm25";dest.mkdir(exist_ok=True)
    readers={w:base.Search(w,True) for w in (190,425)};docs=readers[190].docs;byid={d["id"]:i for i,d in enumerate(docs)}
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);cells=sqlite3.connect(f"file:{certify.DB}?mode=ro",uri=True)
    @lru_cache(maxsize=20000)
    def cert(uid):
        r=cells.execute("select payload from cells where row=?",(uid,)).fetchone()
        return json.loads(r[0]) if r else []
    seals={};qs=study.read(out/"questions.json")
    for q in qs:
        case=q["id"];ref=prepare.hashlib.sha256(case.encode()).hexdigest()[:18];f=dest/(ref+".json.gz");d=byid[q["doc"]];p=q["physicalPage"]-1
        if not f.exists():
            question=q["question"];wanted=years(question);ranges={}
            for w,rd in readers.items():ranges[w]=rd.scores(question,None)
            eligible=[i for i,doc in enumerate(docs) if doc["company"]==q["issuer"]];assert d in eligible
            inputs={}
            for scope,ids in (("issuer",eligible),("filing",[d]),("page",[d])):
                views={};ts={};traces={}
                for w,rd in readers.items():
                    scores,order,seconds=ranges[w];ts["globalLookup"+str(w)+"Seconds"]=seconds
                    arr=rd.coords[order];mask=np.isin(arr[:,0],ids)
                    if scope=="page":mask&=arr[:,1]==p
                    rank=order[mask]
                    if w==190:small=rank
                    for near in (False,True):
                        tm=perf_counter();name=("near" if near else "flat")+str(w)
                        v=page_near(rd,rank,scores,set(map(int,rank))) if near and scope=="page" else rd.pack(rank,scores,near)
                        views[name]=v;ts[name+"Ms"]=1000*(perf_counter()-tm)
                if scope=="page":
                    pk=Packet(readers[190].page_view);raw=readers[190].page_view[d,p]["text"]
                    used=pk.add([Span((d,p),0,len(raw))],base.CAP) if raw else False
                    views["wholePageWhenFits"]=dict(tokens=pk.used,blocks=pk.blocks) if used else views["flat190"]
                tm=perf_counter()
                first=page_rank(db,question,d,p) if scope=="page" else scan.ranked(db,question,ids)
                ts["rowLookupMS"]=1000*(perf_counter()-tm)
                file_years=set(policy.YEARS.findall(question));yrids=[i for i in ids if docs[i]["fileYear"] in file_years]
                tm=perf_counter()
                by_file=scan.ranked(db,question,yrids) if scope=="issuer" and len(file_years)==1 and yrids and yrids!=ids else first
                ts["fileYearExtraMS"]=1000*(perf_counter()-tm)
                def tier(r):
                    ys={c["year"] for c in cert(r["id"])}
                    return 0 if wanted and wanted<=ys else 1 if wanted&ys else 2
                tm=perf_counter();third=sorted(first,key=tier) if wanted else first;ts["sortMs"]=1000*(perf_counter()-tm)
                for method,order in zip(scan.VARIANTS,(first,by_file,third)):
                    tm=perf_counter();units,seeds,unmatched=row.paired(readers[190],small,scan.unique_pages(order),views["flat190"])
                    for end,view in zip(("headers","nearby"),units):views[method+"-"+end]=view
                    traces[method]=dict(seeds=seeds,unmatched=unmatched,eligibleRows=len(order),withCertifiedYear=sum(tier(r)<2 for r in order))
                    ts[method+"BothPackMs"]=1000*(perf_counter()-tm)
                inputs[scope]=dict(views=views,trace=traces,times=ts,eligibility=len(ids))
            f.write_bytes(gzip.compress(json.dumps(dict(id=case,years=sorted(wanted),scopes=inputs),separators=(",",":")).encode(),mtime=0))
        seals[case]=dict(file=f.name,sha256=study.filehash(f))
    assert len(seals)==59
    study.write_once(out/"bm25-search.json",dict(reader=study.filehash(out/"reader-lock.json"),receipts=seals))
    for r in readers.values():r.db.close()
    db.close();cells.close();print("Sealed",len(seals),flush=True)
if __name__=="__main__":run()
