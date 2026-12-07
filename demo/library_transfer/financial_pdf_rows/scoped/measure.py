"""Score three locked candidate rankings and independently replay actual source-operand spans."""
import argparse
import gzip
import json
import sqlite3
from collections import Counter
from pathlib import Path
from statistics import mean, median
from time import sleep

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, score as original, search as base
from demo.library_transfer.financial_pdf_rows import index, score
from demo.library_transfer.financial_pdf_rows import answerability as aa
from demo.library_transfer.geometry.report import table
from . import scan


def delta(rows,arm,control,m):
    v=[(r["arms"][arm][m],r["arms"][control][m]) for r in rows if r["arms"][arm][m] is not None and r["arms"][control][m] is not None]
    return dict(n=len(v),gains=sum(a>b for a,b in v),losses=sum(a<b for a,b in v),ties=sum(a==b for a,b in v),
                meanDifference=mean(a-b for a,b in v) if v else None)


def run(kind):
    out=scan.OUT
    study.write_once(out/"evaluator-lock.json",dict(code=study.filehash(Path(__file__)),content=study.filehash(Path(aa.__file__)),
        source=study.filehash(prepare.QUEST),reader=study.filehash(out/"reader-lock.json")))
    while not (out/(kind+"-search.json")).exists():sleep(10)
    seals=study.read(out/(kind+"-search.json"))
    docs=study.read(prepare.OUT/"documents.json");by_id={d["id"]:d for d in docs};by_blob={d["gitBlob"]:i for i,d in enumerate(docs)}
    qs={q["financebench_id"]:q for q in prepare.read_lines(prepare.QUEST)};pg=base.PageView(docs)
    cohorts={q["id"]:q for q in study.read(prepare.OUT/"eval-cohorts.json")}
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);rows=[]
    for uid,sha in seals["receipts"].items():
        path=out/kind/(uid+".json.gz");assert study.filehash(path)==sha
        packet=json.loads(gzip.decompress(path.read_bytes()));q=qs[uid];labels=original.evidence(q,by_id)
        need,units,found=aa.witnesses(q,docs,by_id,by_blob,pg,db)
        r=dict(id=uid,panel=cohorts[uid]["panel"],years=sorted(need),scope=packet["issuerScope"],arms={},openingOps={},times=packet["times"])
        for name,v in packet["views"].items():
            a=score.assess(v,labels,pg,docs);a.update(aa.evaluate(need,found,aa.addresses(v["blocks"],docs)))
            r["arms"][name]=a
        for loc,tr in packet["trace"].items():
            needed={addr for addr,_ in labels};actual=[];target_cells=[]
            for s in tr["seeds"]:
                d,p=s["doc"],s["page"];blob=docs[d]["gitBlob"]
                actual.append((blob,p));source=pg[d,p]["text"]
                for cell in s["certifiedRequestedCells"]:
                    ya,yb=cell["yearRange"];va,vb=cell["valueRange"]
                    assert int(source[ya:yb])==cell["year"] and source[va:vb]==cell["value"]
                    own=[w for w in found if w["address"]==(blob,p) and w["value"]==(va,vb) and w["yearSpan"]==(ya,yb)]
                    target_cells.append(dict(row=s["row"],blob=blob,doc=d,page=p,year=cell["year"],value=cell["value"],
                         yearRange=cell["yearRange"],valueRange=cell["valueRange"],unit=cell["sourceUnit"],unitCheck=cell["unitCheck"],
                         onMarkedPage=(blob,p) in needed,matchedLabelValueYearProxy=bool(own)))
            r["openingOps"][loc]=dict(rows=len(tr["seeds"]),rowOnOfficialPage=bool(needed&set(actual)),
                candidateRows=tr["candidateRows"],certifiedCandidateRows=tr["certifiedCandidateRows"],cells=target_cells)
        rows.append(r)
    controls=list(rows[0]["arms"]);metrics=("allPages","phraseRecall","numericRecall","labelValue","qualified","qualifiedUnit","sourceTokens")
    groups={}
    for name,subset in [("all",rows)]+[(p,[r for r in rows if r["panel"]==p]) for p in "AB"]:
        groups[name]={a:{k:(sum(r["arms"][a][k] for r in subset) if k not in ("phraseRecall","numericRecall","sourceTokens") else
          mean(r["arms"][a][k] for r in subset if r["arms"][a][k] is not None)) for k in metrics} for a in controls}
    contrasts={}
    cand="printedYear-headers"
    for other in controls:
        if other!=cand:contrasts[other]={m:delta(rows,cand,other,m) for m in metrics[:-1]}
    coverage={}
    for name in scan.VARIANTS:
        opening=[r["openingOps"][name] for r in rows];cells=[c for v in opening for c in v["cells"]]
        coverage[name]=dict(activated=sum(v["rows"]>0 for v in opening),openedRows=sum(v["rows"] for v in opening),
            markedPage=sum(v["rowOnOfficialPage"] for v in opening),questionsWithCertifiedAmounts=sum(bool(v["cells"]) for v in opening),
            certifiedValues=len(cells),uniquePDFValues=len({(c["blob"],c["page"],tuple(c["valueRange"])) for c in cells}),
            matchedLabelValueYearProxy=sum(c["matchedLabelValueYearProxy"] for c in cells),status=dict(Counter(c["unitCheck"] for c in cells)))
    costs={k:median(r["times"][k] for r in rows) for k in rows[0]["times"]}
    res=dict(n=len(rows),kind=kind,metrics=groups,contrasts=contrasts,coverage=coverage,medianMS=costs,cases=rows,
             reader=study.filehash(out/(kind+"-search.json")),evaluation=study.filehash(out/"evaluator-lock.json"))
    study.write_once(out/(kind+"-results.json"),res)
    lines=["# Does the year printed above an amount help locate it?",
        "Exploratory matched comparison across all 138 full-library questions after seeing the unscoped results. Every reader receives the same issuer/filing scope from the original question. All row strategies refill from the same original issuer-level passage ranking. Absolute counts refer to at least one qualifying source operand or all published page identities. They do not grade a final answer.",
        table(["Reader","All marked pages","Marked label / amount","Also requested year","Also requested unit(s)","3-word recall","Source tokens"],
             [[a,x["allPages"],x["labelValue"],x["qualified"],x["qualifiedUnit"],round(x["phraseRecall"],3),round(x["sourceTokens"],1)]
                for a,x in groups["all"].items()]),
        table(["Row location policy","Active / 138","Row on marked page","Certified values opened","Distinct original amounts","Values also with marked label+period"],
              [[a,v["activated"],v["markedPage"],v["certifiedValues"],v["uniquePDFValues"],v["matchedLabelValueYearProxy"]] for a,v in coverage.items()]),
        table(["Year-ranked headers compared with","New / lost page-complete","New / lost labeled rows","New / lost year-qualified","New / lost with printed unit(s)"],
              [[a,*[str(v[m]["gains"])+" / "+str(v[m]["losses"]) for m in ("allPages","labelValue","qualified","qualifiedUnit")]] for a,v in contrasts.items()]),
        "A year certificate verifies 1-to-1 geometric alignment and corroboration by nearby data rows. Explicit cell/unit conflicts, missing scales and scales with unresolved semantics are tracked separately. A returned value can have a valid year and still answer the wrong financial question. The evaluation checks PDF coordinates. It cannot establish superiority on a new set of questions.",
        "[All 138 paired records and per-value quality flags]("+kind+"-results.json) · [Study protocol](../../../../demo/library_transfer/financial_pdf_rows/scoped/protocol.md)"]
    (out/(kind+".md")).write_text("\n\n".join(lines)+"\n");db.close()
    print(kind,groups["all"][cand],coverage,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("kind",choices=["bm25","hybrid"]);run(p.parse_args().kind)
