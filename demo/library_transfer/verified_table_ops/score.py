"""Grade normalized published denotations only after both neutral opening sets are frozen."""
import json
from collections import Counter
from decimal import Decimal
from statistics import mean,median

import numpy as np

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader.engine import tokens

from . import operation, select

ORDINARY=[f"{shape}/{mode}{w}" for shape in ("compact","labels") for w in (190,425) for mode in ("flat","near")]
METHODS=["typed",*ORDINARY,"compact/whole","labels/whole"]


def numeric_gold(expected):
    """One genuine numeric denotation; dates, text or multi-valued lists remain separate."""
    return len(expected)==1 and operation.number(expected[0]) is not None


def equivalent(predicted,expected):
    """Order-independent published value-set match using normalized text or numbers within 1e-6."""
    if predicted is None:return False
    def same(a,b):
        if operation.norm(a)==operation.norm(b):return True
        x,y=operation.number(a),operation.number(b)
        return bool(x is not None and y is not None and abs(x[0]-y[0])<Decimal("0.000001")
                    and (not x[1] or not y[1] or x[1]==y[1]))
    return (len({operation.norm(a) for a in predicted})==len({operation.norm(b) for b in expected})
            and all(any(same(a,b) for a in predicted) for b in expected)
            and all(any(same(a,b) for b in expected) for a in predicted))


def rows():
    result=[]
    for p in "AB":assert (select.OUT/p/"openings/complete.json").exists()
    for p in "AB":
        base=select.OUT/p
        locks=study.read(base/"openings/complete.json")
        qmap={r["id"]:r for r in study.read(base/"questions.json")}
        keys=study.read(base/"eval/answers.json")
        for ref in keys:
            uid=ref["id"]; path=base/"openings"/(uid+".json.gz");assert study.filehash(path)==locks["packets"][uid]
            row=search.load(path);q=qmap[uid]
            t=operation.Table.read(base/"tables"/(q["document"]+".tsv"));assert row["source"]==t.sha
            gold=ref["answer"]
            for who,expr in row["programs"].items():
                f=expr["full"]
                # Reexecute before grading and reopen all exact original data coordinates.
                check=operation.execute(t,expr["expression"])
                assert check["answer"]==f["answer"] and check.get("receiptSHA256")==f.get("receiptSHA256")
                for cap in (160,900):
                    within=f["wireTokens"]<=cap
                    data=dict(id=uid,document=q["document"],panel=p,cohort=q["cohort"],mode=who,cap=cap,
                              gold=gold,numeric=numeric_gold(gold),op=expr["expression"]["op"] if expr["expression"] else None,
                              fullBytes=len(json.dumps(f.get("receipt"),ensure_ascii=False).encode()),rows=len(t.rows),columns=len(t.head),
                              planMs=row["planMs"],ingestMs=row["lexiconIngestMs"],args=f["argumentTokens"],
                              declaredCells=len(f.get("receipt",{}).get("inputCells",[])),arms={})
                    data["arms"]["typed"]=dict(right=within and equivalent(f["answer"],gold),
                              certifiedRight=within and f["certificate"] and equivalent(f["answer"],gold),issued=f["answer"] is not None,
                              within=within,tokens=f["wireTokens"],ms=f["computeMs"]+row["planMs"],actual=f["answer"])
                    for arm in METHODS[1:]:
                        key=f"{arm}/{cap}";v=expr["ordinary"][key];pkt=row["openings"][key]
                        data["arms"][arm]=dict(right=equivalent(v["answer"],gold),
                             certifiedRight=v["certificate"] and equivalent(v["answer"],gold),issued=v["answer"] is not None,
                             within=pkt.get("fits",True),tokens=pkt["tokens"],ms=row["planMs"]+v["computeMs"]+pkt["ms"],actual=v["answer"])
                    result.append(data)
    return result


def summarize(rs):
    methods={}
    for method in METHODS:
        vals=[r["arms"][method] for r in rs]
        methods[method]=dict(exact=sum(v["right"] for v in vals),certified=sum(v["certifiedRight"] for v in vals),
                             issued=sum(v["issued"] for v in vals),underCap=sum(v["within"] for v in vals),
                             meanWire=mean(v["tokens"] for v in vals),medianMs=median(v["ms"] for v in vals))
    best=max(ORDINARY,key=lambda method:methods[method]["exact"])
    wins=sum(r["arms"]["typed"]["right"] and not r["arms"][best]["right"] for r in rs)
    losses=sum(not r["arms"]["typed"]["right"] and r["arms"][best]["right"] for r in rs)
    rng=np.random.default_rng(412097); draws=np.zeros((4000,len(ORDINARY)+1))
    for panel in ("A","B"):
        for cohort in ("natural","quantity_wording"):
            group=[r for r in rs if r["panel"]==panel and r["cohort"]==cohort]
            if group:
                arr=np.array([[r["arms"][k]["right"] for k in ["typed",*ORDINARY]] for r in group],dtype=int)
                picks=rng.integers(len(group),size=(4000,len(group)));draws+=arr[picks].sum(axis=1)
    delta=(draws[:,0]-draws[:,1:].max(axis=1))*100/len(rs)
    return dict(n=len(rs),methods=methods,bestOrdinary=best,wins=wins,losses=losses,
                planned=sum(r["op"] is not None for r in rs),operations=dict(Counter(r["op"] or "decline" for r in rs)),
                inspectedRowsMedian=median(r["rows"] for r in rs),medianIngestMs=median(r["ingestMs"] for r in rs),
                meanPlanArgumentTokens=mean(r["args"] for r in rs),medianReceiptBytes=median(r["fullBytes"] for r in rs if r["arms"]["typed"]["issued"]) if any(r["arms"]["typed"]["issued"] for r in rs) else None,
                meanSourceInputCells=mean(r["declaredCells"] for r in rs),gainPP=(wins-losses)*100/len(rs),
                bootstrap95PP=np.quantile(delta,[.025,.975]).tolist())


def run():
    rr=rows(); groups={}
    for cap in (160,900):
        for p in ("A","B","both"):
            for who in ("automatic","independent"):
                for label in ("all","natural","quantity_wording","numeric","quantity_numeric","natural_numeric"):
                    ss=[r for r in rr if r["mode"]==who and r["cap"]==cap and (p=="both" or r["panel"]==p)
                        and (label=="all" or label==r["cohort"] or(label=="numeric" and r["numeric"])
                             or (label=="quantity_numeric" and r["cohort"]=="quantity_wording" and r["numeric"])
                             or (label=="natural_numeric" and r["cohort"]=="natural" and r["numeric"]))]
                    if ss:groups[f"{cap}/{p}/{who}/{label}"]=summarize(ss)
    panels=[groups[f"900/{p}/automatic/quantity_numeric"]["gainPP"] for p in ("A","B")]
    pooled=groups["900/both/automatic/quantity_numeric"]["gainPP"]
    d=dict(groups=groups,rows=rr,primaryPromotion=bool(pooled>=5 and min(panels)>0),
           criterion=study.read(select.OUT/"native-reserve.json")["sourcePromotion"],panelGainsPP=panels,pooledGainPP=pooled)
    study.write_once(select.OUT/"results.json",d)
    text=["# Calculate on a verified source table",
          "The local reader loaded 144 distinct original tables and their source HTML, TSV, CSV and page metadata. It answered the human question about its given table. At ingestion it mapped cells to row and column addresses. At query time a typed expression could count, sum, average, compare, or return a filtered value. Each complete calculation saved the source revision, predicate, every inspected row, matching rows, contributing cell addresses and values. "
          "A valid execution certificate verifies what the expression calculated. Separate scoring checked whether its answer matched the publisher’s denotation. Competing passage readers were given the identical expression and could calculate over all fully visible cells, including partial-table guesses."]
    for cap in (160,900):
        text.append(f"## {cap}-token source allowance")
        text.append(table(["Question cohort and caller","Cases","Plans","Computed answers","Typed exact","Strongest passage exact","Passage method","Typed change, pp","95% paired interval, pp"],[
              [f"{p} / {who} / {lab}",g["n"],g["planned"],g["methods"]["typed"]["issued"],g["methods"]["typed"]["exact"],
               g["methods"][g["bestOrdinary"]]["exact"],g["bestOrdinary"],round(g["gainPP"],2),[round(x,2) for x in g["bootstrap95PP"]]]
              for who in ("automatic","independent") for p,lab in [("both","all"),("both","natural"),("both","quantity_wording"),
                  ("both","numeric"),("both","quantity_numeric"),("A","quantity_numeric"),("B","quantity_numeric")]
              if (g:=groups.get(f"{cap}/{p}/{who}/{lab}"))]))
        m=groups[f"{cap}/both/automatic/quantity_numeric"]
        text.append(table(["Reader, on quantity-wording numeric keys","Exact","Correct with complete input scope","Mean visible response tokens","Median warm lookup + compute ms"],
                          [[k,v["exact"],v["certified"],round(v["meanWire"],1),round(v["medianMs"],2)] for k,v in m["methods"].items()]))
        text.append(f"The automatic caller’s expression cost an additional {m['meanPlanArgumentTokens']:.1f} tokens per selected case on average. The median source has {m['inspectedRowsMedian']:.0f} data rows. "
                    f"Service-side lexicon construction took a median {m['medianIngestMs']:.2f} ms per table. Its executed receipts occupy a median {m['medianReceiptBytes']} bytes before compression. Every input remains openable by its row and column address.")
    text.append(f"The prespecified promotion rule {'passed' if d['primaryPromotion'] else 'did not pass'}. "
                "The strongest ordinary condition is selected over eight combinations of source display, chunk length and neighboring text, including re-selection on each bootstrap draw. Rows remain paired by original table and resampled within panel and question-selection stratum. A whole-table text read is a separate control. Its reported token mean includes zero for requests that exceed the cap. "
                "Timings cover the local search and deterministic executor. Full model context, answer quality, tool selection, and user latency require a live agent trial. The charge for full receipts is stored and service-side; the compact response is what a single caller would receive. The task starts with one known table. "
                "[Publisher’s benchmark](https://github.com/ppasupat/WikiTableQuestions)")
    (select.OUT/"readout.md").write_text("\n\n".join(text)+"\n")


if __name__=="__main__":run()
