"""Score visible original source and row-candidate localization only after the search packets are sealed."""
import argparse
from collections import defaultdict
import gzip
import json
import re
import sqlite3
from statistics import mean,median
from pathlib import Path
from time import sleep

import numpy as np
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.filing_scope import prepare,score as original,search as base
from . import index,search

NUM=re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?(?:%)?(?![\w.])")
ARMS=("flat190","near190","flat425","near425","seedHeaders","seedNearby","globalHeaders","globalNearby")


def numbers(s):
    return {n.replace(",","") for n in NUM.findall(s)}


def feats(s):
    w=original.wordseq(s);n=min(len(w),3)
    return original.shingles(w,n) if n else set()


def assess(view, labels,pages,docs):
    spans,_=original.unpack(view,pages,docs);need={addr for addr,_ in labels};seen=set(spans)
    phrases=[];numerals=[]
    for addr,text in labels:
        f=feats(text);n=numbers(text);parts=spans.get(addr,[])
        actual={g for part in parts for g in feats(part)}
        vals={v for part in parts for v in numbers(part)}
        if f:phrases.append(len(actual&f)/len(f))
        if n:numerals.append(len(vals&n)/len(n))
    return dict(allPages=need<=seen,pageRecall=len(need&seen)/len(need),phraseRecall=mean(phrases) if phrases else None,
                numericRecall=mean(numerals) if numerals else None,sourceTokens=view["tokens"])


def eligibility(db,by_blob,pages,labels):
    has_row=overlap=False
    for (blob,pg),excerpt in labels:
        i=by_blob[blob];words=" "+" ".join(original.wordseq(excerpt))+" ";nums=numbers(excerpt)
        for a,b,label in db.execute("select a,b,label from coords where doc=? and page=?",(i,pg)):
            has_row=True
            if not nums:continue
            lp=" ".join(original.wordseq(label))
            if lp and " "+lp+" " in words and nums&numbers(pages[i,pg]["text"][a:b]):
                overlap=True;break
    return dict(officialPageHasRow=has_row,markedExcerptMatchesLabelAndValue=overlap)


def scores(rows):
    return {arm:{metric:round(mean(r["arms"][arm][metric] for r in rows if r["arms"][arm][metric] is not None),5)
                     if any(r["arms"][arm][metric] is not None for r in rows) else None
                 for metric in ("allPages","pageRecall","phraseRecall","numericRecall","sourceTokens")}|{
                     "completeCount":sum(r["arms"][arm]["allPages"] for r in rows)}
            for arm in ARMS}


def paired(rows,other,metric,strategy):
    rng=np.random.default_rng(71086);vals=defaultdict(list)
    for row in rows:
        a,b=row["arms"][strategy][metric],row["arms"][other][metric]
        if a is not None and b is not None:vals[row["issuer"]].append(float(a)-float(b))
    if not vals:return None
    c=list(vals.values());s=np.asarray([sum(v) for v in c]);n=np.asarray([len(v) for v in c])
    ix=rng.integers(len(c),size=(3000,len(c)));arr=100*s[ix].sum(axis=1)/n[ix].sum(axis=1)
    return dict(deltaPP=round(float(100*s.sum()/n.sum()),2),intervalPP=[round(float(x),2) for x in np.quantile(arr,[.025,.975])])


def freeze():
    study.write_once(index.OUT/"evaluator-lock.json",dict(code=study.filehash(Path(__file__)),reader=study.filehash(index.OUT/"reader-lock.json"),
        contentCheck="Each official excerpt contributes equal weight within its human question. Compute distinct three-word sequence recall and distinct number-string recall in spans actually visible on that excerpt's physical page. Numeral recall uses only nonempty numeric target sets, including dates and subject to transcription. Keep separate the binary return of all marked physical page identities."))


def run(kind):
    freeze()
    while not (index.OUT/(kind+"-search.json")).exists():sleep(10)
    docs=study.read(prepare.OUT/"documents.json");by_id={d["id"]:d for d in docs};by_blob={d["gitBlob"]:i for i,d in enumerate(docs)}
    pg=base.PageView(docs);db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True)
    qmap={q["financebench_id"]:q for q in prepare.read_lines(prepare.QUEST)}
    cohorts={r["id"]:r for r in study.read(prepare.OUT/"eval-cohorts.json")}
    manifest=study.read(index.OUT/(kind+"-search.json"));baseclips={w:study.read(prepare.OUT/f"{kind}-search-{w}.json") for w in (190,425)}
    rows=[]
    for uid,sha in manifest["packets"].items():
        path=index.OUT/kind/(uid+".json.gz");assert study.filehash(path)==sha
        pkt=json.loads(gzip.decompress(path.read_bytes()));q=qmap[uid];c=cohorts[uid];labels=original.evidence(q,by_id)
        needed={k for k,_ in labels};r=dict(id=uid,panel=c["panel"],issuer=c["company"],kind=c["kind"],arms={},strategies={},
                                            **eligibility(db,by_blob,pg,labels))
        for w,s in baseclips.items():
            f=prepare.TEMP/f"{kind}-rank-v2-{w}"/(uid+".json.gz");assert study.filehash(f)==s["receipts"][uid]
            ordinary=json.loads(gzip.decompress(f.read_bytes()))
            for arm in ("flat","near"):r["arms"][arm+str(w)]=assess(ordinary["views"][arm],labels,pg,docs)
        for strategy,b in pkt["results"].items():
            for method in ("headers","nearby"):
                r["arms"][strategy+method.title()]=assess(b[method],labels,pg,docs)
            first=[(docs[d]["gitBlob"],p) for d,p,_,_ in b["firstStage"]]
            r["strategies"][strategy]=dict(seeds=len(b["seeds"]),headTokens=(b["seeds"][-1]["sourcePrefixTokens"] if b["seeds"] else 0),
                scopeMatched=bool(first and first[0] in needed),anyTopThree=bool(needed&set(first[:3])),
                allTopThree=needed<=set(first[:3]),unmatched=b["unmatched"],lookupMs=b["lookupMs"],pairedPackMs=b["pairedRenderMs"])
        rows.append(r)
    assert len(rows)==138
    slices={"all":rows,"A":[r for r in rows if r["panel"]=="A"],"B":[r for r in rows if r["panel"]=="B"],
            "table-label/value in marked evidence":[r for r in rows if r["markedExcerptMatchesLabelAndValue"]],
            "no matched original table label/value":[r for r in rows if not r["markedExcerptMatchesLabelAndValue"]]}
    sets={k:dict(n=len(v),metrics=scores(v)) for k,v in slices.items() if v}
    gates={};contrasts={}
    for strat in ("seed","global"):
        cand=strat+"Headers";same=strat+"Nearby"
        for m in ("allPages","phraseRecall","numericRecall"):
            ctrl=max(ARMS[:4],key=lambda arm:sets["all"]["metrics"][arm][m])
            comparisons={}
            for other in (same,ctrl):
                comparisons[other]=paired(rows,other,m,cand)
            contrasts[f"{strat}/{m}"]=dict(strongestOrdinary=ctrl,comparisons=comparisons)
            by_panel=[sets[k]["metrics"][cand][m]-sets[k]["metrics"][same][m] for k in ("A","B")]
            gates[f"{strat}/{m}"]=(m in ("allPages","phraseRecall") and comparisons[same]["deltaPP"]>=5 and min(by_panel)>0 and
                                   sets["all"]["metrics"][cand][m]>=sets["all"]["metrics"][ctrl][m])
    ops={}
    for strat in ("seed","global"):
        vals=[v["strategies"][strat] for v in rows]
        ops[strat]=dict(activated=sum(bool(r["seeds"]) for r in vals),seeds=sum(r["seeds"] for r in vals),unmatched=sum(r["unmatched"] for r in vals),
            firstRowHitsMarkedPage=sum(r["scopeMatched"] for r in vals),anyAmongFirstThree=sum(r["anyTopThree"] for r in vals),
            allAmongFirstThree=sum(r["allTopThree"] for r in vals),medianPrefixTokens=median(r["headTokens"] for r in vals),
            medianLookupMs=median(r["lookupMs"] for r in vals),medianBothRenderingMs=median(r["pairedPackMs"] for r in vals))
    result=dict(n=138,kind=kind,search=study.filehash(index.OUT/(kind+"-search.json")),eval=study.filehash(index.OUT/"evaluator-lock.json"),
        index=study.read(index.OUT/"index.json"),officialPageHasRow=sum(r["officialPageHasRow"] for r in rows),
        labelValueOverlap=sum(r["markedExcerptMatchesLabelAndValue"] for r in rows),groups=sets,contrasts=contrasts,gates=gates,operations=ops,rows=rows)
    study.write_once(index.OUT/(kind+"-results.json"),result)
    lines=["# Original PDF table rows and their printed headers · "+kind,
           f"All 138 reserved original questions searched 368 complete PDF filings. Candidates and ordinary readers shared physical page references and a 900-token source ceiling. The row detector found a row on at least one marked page for {result['officialPageHasRow']}/138 questions. For {result['labelValueOverlap']}/138 an annotated excerpt also contained an original detected row label and a number from that same row. This identifies table-like evidence; it does not establish that every such question requires a table.",
           table(["Packet","All official pages","Mean page recall","Mean 3-word recall","Mean number recall","Mean source tokens"],
                 [[a,m["completeCount"],m["pageRecall"],m["phraseRecall"],m["numericRecall"],m["sourceTokens"]] for a,m in sets["all"]["metrics"].items()]),
           table(["Source locator","Activated / 138","Rows opened","First row on marked page","One of first 3","Equal-cost prefix tokens, median","Added lookup ms, median","Both renderings ms, median"],
                 [[k,v["activated"],v["seeds"],v["firstRowHitsMarkedPage"],v["anyAmongFirstThree"],v["medianPrefixTokens"],round(v["medianLookupMs"],2),round(v["medianBothRenderingMs"],2)] for k,v in ops.items()]),
           table(["Candidate","Metric","Control","Difference, pp","95% issuer interval"],[
               [name.split("/")[0],name.split("/")[1],other,r["deltaPP"],r["intervalPP"]] for name,v in contrasts.items() for other,r in v["comparisons"].items()]),
           "The operation uses unmodified original ranges. Each structured prefix and its physical-neighborhood control begin from identical row selections with exactly equal rendered source and citation cost. The ordinal full-page endpoints and phrase/number recall remain source diagnostics. The preserved source values may be inappropriate for a particular date or comparison. Source-follow-up gate passed: "+str(any(gates.values()))+".",
           "[All 138 source-level outcomes, including both original panels and the table/prose slices]("+kind+"-results.json) · [Protocol](../../../demo/library_transfer/financial_pdf_rows/protocol.md)"]
    (index.OUT/(kind+".md")).write_text("\n\n".join(lines)+"\n")
    print(kind,"source primary gates",gates,flush=True)


if __name__=="__main__":
    c=argparse.ArgumentParser();c.add_argument("kind",choices=["freeze","bm25","hybrid"]);a=c.parse_args()
    if a.kind=="freeze":freeze()
    else:run(a.kind)
