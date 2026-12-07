"""Benchmark an index-range pushdown while verifying the entire ordered 480-row response."""
from collections import defaultdict
from hashlib import sha256
from statistics import median,mean
from time import perf_counter
import sqlite3

import numpy as np
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare as filing,policy
from demo.library_transfer.financial_pdf_rows import index
from demo.library_transfer.financial_pdf_rows.finqa_originals import prepare as fresh
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader.engine import terms
from .scan import OUT

def run():
    docs=study.read(filing.OUT/"documents.json");byid={v["id"]:i for i,v in enumerate(docs)}
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True)
    start=perf_counter();pg={};dc=defaultdict(list)
    for d,p,lo,hi in db.execute("select doc,page,min(id),max(id) from coords group by doc,page"):
        pg[(d,p)]=(lo,hi);dc[d].append((lo,hi))
    doc={d:(vs[0][0],vs[-1][1]) for d,vs in dc.items()};buildMS=(perf_counter()-start)*1000
    cases=[]
    for q in study.read(index.OUT/"questions.json"):
        ids,_=policy.resolve(q['question'],docs,"primary")
        cases.append((q['id'],q['question'],"FinanceBench issuer",ids,None))
    for q in study.read(fresh.OUT/"questions.json"):
        d=byid[q["doc"]];options=(("FinQA issuer",[i for i,x in enumerate(docs) if x["company"]==q["issuer"]],None),("FinQA filing",[d],None),("FinQA page",[d],q["physicalPage"]-1))
        cases.extend((q["id"],q["question"],sc,ids,p) for sc,ids,p in options)
    ordered=sorted(cases,key=lambda v:sha256(("row-range-benchmark/"+v[0]+v[2]).encode()).hexdigest());out=[]
    for uid,q,scope,ids,page in ordered:
        words=terms(q)[:55];expr=" OR ".join('"'+w.replace('"','""')+'"' for w in words)
        if page is not None:ranges=[pg[k] for d in ids if (k:=(d,page)) in pg]
        else:ranges=[doc[d] for d in (ids if ids is not None else doc) if d in doc]
        pair={};reverse=int(sha256((uid+scope).encode()).hexdigest()[:8],16)%2
        for optimized in (bool(reverse),not bool(reverse)):
            sql="select c.id from item cross join coords as c on c.id=item.rowid where item match ?";args=[expr]
            if optimized and ranges:
                sql+=" and item.rowid>=? and item.rowid<=?";args.extend([min(v[0] for v in ranges),max(v[1] for v in ranges)])
            if ids is not None:sql+=" and c.doc in ("+",".join("?" for _ in ids)+")";args.extend(ids)
            if page is not None:sql+=" and c.page=?";args.append(page)
            sql+=" order by rank limit 480";before=perf_counter()
            vals=[v[0] for v in db.execute(sql,args)] if words and (ranges or not optimized) else []
            pair[optimized]=(vals,1000*(perf_counter()-before))
        std,t0=pair[False];fast,t1=pair[True]
        out.append(dict(id=uid,scope=scope,orderedRowsEqual=std==fast,records=len(std),baseMs=t0,boundedMs=t1,
          sha256=sha256(",".join(map(str,std)).encode()).hexdigest(),boundedSHA=sha256(",".join(map(str,fast)).encode()).hexdigest(),
          optimizedFirst=bool(reverse)))
    groups={}
    for sc in sorted({r['scope'] for r in out}):
        rows=[r for r in out if r['scope']==sc];g={"n":len(rows),"same":sum(r['orderedRowsEqual'] for r in rows),"maxRows":max(r['records'] for r in rows)}
        for name in ("baseMs","boundedMs"):g[name]=dict(median=median(r[name] for r in rows),p95=float(np.quantile([r[name] for r in rows],.95)))
        groups[sc]=g
    study.write_once(OUT/"range-pushdown.json",dict(rangeConstructionMS=buildMS,documents=len(doc),pages=len(pg),cases=out,groups=groups,
       methodology="Both operations use identical full-corpus BM25 weights, query words, eligibility predicate, rank order and up to 480 results. Bounded lookup adds only minimum and maximum contiguous rowid of the already selected source range. Hash-interleaved arm order; warm local SQLite read-only process, no fresh embeddings and no end-to-end agent output."))
    lines=["# Speed of returning the same scoped row ranking",
        "Every lookup returned the entire ordered candidate-ID list, up to 480 records. The additional source range lets SQLite skip postings outside the supplied issuer, file or page without changing its corpus-wide BM25 weights. Both calls still tested the original exact eligibility predicate. Timing is local warm wall time, measured with the two operations in hash-selected order for each original question.",
        table(["Existing scope","Identical candidate order","Ordinary median / 95th ms","Range-restricted median / 95th ms"],
              [[s,f"{g['same']}/{g['n']}",f"{g['baseMs']['median']:.1f} / {g['baseMs']['p95']:.1f}",
                f"{g['boundedMs']['median']:.1f} / {g['boundedMs']['p95']:.1f}"] for s,g in groups.items()]),
        f"Computing all original row bounds for {len(doc)} files with detected rows and {len(pg)} nonempty pages took {buildMS:.1f} ms once. These IDs are a local SQLite implementation detail. The equivalent Cosmos query plan and real application latency still require deployment measurements.",
        "[Hashes and timings for every complete ranked response](range-pushdown.json)"]
    (OUT/"range-pushdown.md").write_text("\n\n".join(lines)+"\n");print(groups,flush=True);db.close()

if __name__=="__main__":run()
