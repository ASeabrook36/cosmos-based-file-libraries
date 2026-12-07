"""Evaluate independently published FinQA source references after fresh reader/keys freeze."""
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean,median
from time import sleep
import numpy as np
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare as filing,score as old,search as base
from demo.library_transfer.financial_pdf_rows.answerability import addresses
from demo.library_transfer.financial_pdf_rows.scoped import finqa_feasibility as archive
from demo.library_transfer.geometry.report import table
from . import prepare,evidence

METRICS=("sourcePage","anyMark","allMarks","anyProgram","allProgram","allProgramQualified","completeJoint")

def freeze():
    p=prepare.OUT
    study.write_once(p/"evaluation-lock.json",dict(code=study.filehash(Path(__file__)),mapper=study.filehash(Path(evidence.__file__)),
        design=study.filehash(p/"selection.json"),reader=study.filehash(p/"reader-lock.json"),
        acceptance="Each expert numeric literal other than a program reference or predefined constant must occur in a marked source row with its complete printed row label, or on a source line with an original narrative anchor. Qualified means any explicit year in that expert column is visible at its registered printed header. Joint also requires one original witness from every marked source row or passage. Unmapped is retained as false; report its size. Numerals are normalized through exact decimal equivalence, allowing printed comma/dollar/percent formatting. We deliberately do not infer unobserved powers of 100 or 1,000."))

def keys():
    freeze();out=prepare.OUT;qs=study.read(out/"questions.json")
    pub={r["id"]:r for part in ("dev","test") for r in study.read(archive.ARCHIVE/("finqa-"+part+".json"))}
    docs=study.read(filing.OUT/"documents.json");byid={d["id"]:i for i,d in enumerate(docs)};pg=base.PageView(docs)
    refs={}
    for q in qs:
        orig=pub[q["id"]];src=pg[byid[q["doc"]],q["physicalPage"]-1]["text"]
        k=evidence.key(orig,src)
        refs[q["id"]]=dict(accepted=k,sourceDigest=hashlib.sha256(src.encode()).hexdigest(),
            possible=evidence.eval_key(k,[(0,len(src))]),program=orig["qa"]["program"],answer=orig["qa"]["answer"],
            markedPublisherText=orig["qa"]["gold_inds"])
    study.write_once(out/"source-keys.json",refs)
    return refs

def contrast(rows,scope,candidate,control,m):
    by=defaultdict(list)
    for r in rows:by[r["blob"]].append(float(r["scopes"][scope][candidate][m])-float(r["scopes"][scope][control][m]))
    vals=list(by.values());s=np.asarray([sum(x) for x in vals]);n=np.asarray([len(x) for x in vals])
    rng=np.random.default_rng(81722);ix=rng.integers(len(n),size=(3000,len(n)));d=s[ix].sum(1)/n[ix].sum(1)*100
    return dict(wins=sum(z>0 for v in vals for z in v),losses=sum(z<0 for v in vals for z in v),
                   differencePP=round(100*s.sum()/n.sum(),2),clusterInterval=[round(float(v),2) for v in np.quantile(d,[.025,.975])])

def run():
    ref=keys();out=prepare.OUT
    while not (out/"bm25-search.json").exists():sleep(10)
    qs=study.read(out/"questions.json");docs=study.read(filing.OUT/"documents.json");pg=base.PageView(docs);byid={d["id"]:i for i,d in enumerate(docs)}
    seal=study.read(out/"bm25-search.json");rows=[]
    for q in qs:
        uid=q["id"];s=seal["receipts"][uid];f=out/"bm25"/s["file"];assert study.filehash(f)==s["sha256"]
        pkt=json.loads(gzip.decompress(f.read_bytes()));assert uid==pkt["id"];target=q["blob"],q["physicalPage"]-1
        src=pg[byid[q["doc"]],target[1]]["text"];assert hashlib.sha256(src.encode()).hexdigest()==ref[uid]["sourceDigest"]
        k=ref[uid]["accepted"];rec=dict(id=uid,panel=q["panel"],blob=q["blob"],issuer=q["issuer"],givenYears=pkt["years"],scopes={},openingTimes={},possible=ref[uid]["possible"])
        for scope,v in pkt["scopes"].items():
            data={}
            for name,view in v["views"].items():
                _,render=old.unpack(view,pg,docs);ranges=addresses(view["blocks"],docs)
                mark=evidence.eval_key(k,ranges.get(target,[]))
                data[name]=dict(tokens=view["tokens"],sourcePage=target in ranges,**mark)
            rec["scopes"][scope]=data;rec["openingTimes"][scope]=v["times"]
        rows.append(rec)
    assert len(rows)==59
    groups={"all":rows,"panel A":[r for r in rows if r["panel"]=="A"],"panel B":[r for r in rows if r["panel"]=="B"],
        "question has explicit year":[r for r in rows if r["givenYears"]],"no explicit year":[r for r in rows if not r["givenYears"]],
        "full joint independently mapped":[r for r in rows if r["possible"]["completeJoint"]]}
    results={};pair={}
    for name,g in groups.items():
        if not g:continue
        results[name]={"n":len(g),"scopes":{}}
        for scope in rows[0]["scopes"]:
            res={};cmp={};cand="printedYear-headers"
            for arm in rows[0]["scopes"][scope]:
                res[arm]={m:sum(r["scopes"][scope][arm][m] for r in g) for m in METRICS}
                res[arm]["meanTokens"]=round(mean(r["scopes"][scope][arm]["tokens"] for r in g),2)
                if arm!=cand:cmp[arm]={m:contrast(g,scope,cand,arm,m) for m in ("sourcePage","allProgram","allProgramQualified","completeJoint")}
            results[name]["scopes"][scope]=res;pair[name+"/"+scope]=cmp
    possible={m:sum(r["possible"][m] for r in rows) for m in METRICS if m!="sourcePage"}
    times={scope:{k:median(r["openingTimes"][scope][k] for r in rows) for k in rows[0]["openingTimes"][scope]} for scope in rows[0]["scopes"]}
    result=dict(n=59,sourceMap=study.filehash(out/"source-keys.json"),sealed=study.filehash(out/"bm25-search.json"),
        possibleOnExactMarkedPage=possible,groups=results,contrasts=pair,medianTimes=times,rows=rows)
    study.write_once(out/"bm25-results.json",result)
    lines=["# Fresh expert questions against their original financial PDFs",
       f"All 59 previously unused questions came from 18 source pages in 14 annual reports from eight companies. The original task supplied a particular report page. Active filing is the primary retrieval setting; the issuer-wide and original-page scopes are reported separately. The independent witness mapper recovered a complete set of qualified program inputs and marked source targets for {possible['completeJoint']}/59 on the full correct page. All 59 remain in the denominator.",
       ]
    for sc in ("filing","issuer","page"):
        lines.extend(["## "+sc.title()+" scope",table(["Reader","Correct page","One witness per marked line","One program input","Every program input","Every dated input","All inputs and marks","Mean tokens"],
          [[a,*[v[m] for m in ("sourcePage","allMarks","anyProgram","allProgram","allProgramQualified","completeJoint","meanTokens")]]
           for a,v in results["all"]["scopes"][sc].items()])])
    lines+=["The matching program operands use independent expert annotations, actual original PDF row labels or prose, and dates in the expert's own column headers when available. This does not measure final answers, does not reward other source pages and may miss valid alternative evidence or arithmetic routes. Program constants are exempt. The JSON includes all source and corpus limitations, both issuer panels, subgroups by explicit query year and document-clustered paired intervals.","[Full paired results](bm25-results.json) · [Original source keys](source-keys.json) · [Frozen protocol](../../demo/library_transfer/financial_pdf_rows/finqa_originals/protocol.md)"]
    (out/"bm25.md").write_text("\n\n".join(lines)+"\n");print(possible,results["all"]["scopes"]["filing"]["printedYear-headers"],flush=True)

if __name__=="__main__":run()
