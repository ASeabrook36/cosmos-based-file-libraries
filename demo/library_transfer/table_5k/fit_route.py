"""Replay exact answer/grading receipts for a deterministic, content-size-only route on the locked cohort."""
from collections import Counter
from statistics import mean
from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import answers, planning, prepare
from demo.library_transfer.reader.engine import tokens
from . import report,run

def execute():
    full, _ = report.measurements()
    all_native=report.native.load()
    inputs={(r["id"],r["tier"],r["arm"],r["cap"]):r for r in all_native}
    original=prepare.OUT
    supplemental=run.OUT
    qs=planning.inventory()
    locked=study.read(supplemental/"answers.json")["cases"]
    receipts={}
    for path,sha in locked.items():
        r=study.read(supplemental/path)
        assert study.filehash(supplemental/path)==sha
        receipts[r["id"],r["tier"]]=r
    verify=study.read(supplemental/"offline-verification.json")
    assert verify["answers"]==64
    costs={}
    selected=[]
    for cap in (160,900):
        method={}
        for key in ("ordinary","wholeOtherwiseOrdinary","wholeOtherwiseCalc900"):
            routed=[];baseline=[]
            for row in full:
                uid,tier=row["id"],row["tier"]
                opening=search.load(supplemental/"openings"/(uid+".json.gz"))
                source_fits=opening["whole"] and tokens(opening["text"])<=cap
                normal=inputs[uid,tier,"ordinary",cap]
                if source_fits and key!="ordinary":
                    receipt=receipts[uid,tier]
                    question=qs[uid]
                    prompt=answers.prompt(question,opening,None)
                    assert prepare.old.history.select.digest(prompt)==receipt["promptSHA256"]
                    raw=study.read(supplemental/"sessions"/receipt["receipt"]/"receipt.json")
                    assert raw["inputSHA256"]==receipt["promptSHA256"] and raw["decision"]==receipt["decision"]
                    used=dict(**row,modelSessions=1,route="source-order whole",physicalFinal=receipt["receipt"],stage=supplemental.name)
                else:
                    fallback=inputs[uid,tier,"full",900] if key=="wholeOtherwiseCalc900" else normal
                    used=dict(**fallback,route=fallback["arm"]+" "+str(fallback["cap"]),stage=original.name)
                baseline.append(normal);routed.append(used)
                selected.append(dict(cap=cap,method=key,id=uid,tier=tier,fits=source_fits,bytesSelectedFrom=used["stage"],
                                     physicalFinal=used["physicalFinal"],physicalPlan=used.get("physicalPlan"),
                                     route=used["route"],supported=used["supported"],matched=used["exact"]))
            method[key]=dict(byTier={t:report.sums([r for r in routed if t=="all" or r["tier"]==t]) for t in ("all","luna","sol")},
                 comparedWithOrdinary=report.paired(routed,baseline,"supported"),routes=dict(Counter(r["route"] for r in routed)),
                 meanSessions=mean(r["modelSessions"] for r in routed),meanLocalMs=mean(r["localMs"] for r in routed))
        costs[str(cap)]=method
    dest=supplemental/"size-route.json"
    study.write_once(dest,dict(comparisons=costs,rows=selected,gradedSourceHashes={
        "whole":study.filehash(supplemental/"grades.json"),"native":study.filehash(original/"final-grades.json")},
        verifiedAnswers=verify["answers"],notes="Post-hoc, known-table; no model jobs. 160 oversize-to-900 calculator changes the allowance."))
    rows=["# Give the ordinary reader the whole table whenever it fits","",
          "On the same 32 original WikiTableQuestions tables, the router counted the exact tokens of the complete rendered table, original citation and preview. When all fit it reused the byte-identical original model prompt, answer and support grade. Oversize sources used the previously graded ranked passage and neighbor. A separate exploratory route sent oversize cases to the original 900-token all-row calculator. Its 160-token entry point can therefore spend 900 tokens.",
          "","| Initial cap | Method | Whole / 32 | Supported Luna / 32 | Supported Sol / 32 | Total / 64 | Mean source / provider input / output | Median seconds | Mean final + planning turns |",
          "|---:|---|---:|---:|---:|---:|---|---:|---:|"]
    for cap,met in costs.items():
        for name,record in met.items():
            sc=record["byTier"];avg=sc["all"];nw=record["routes"].get("source-order whole",0)//2
            rows.append(f"| {cap} | {name} | {nw} | {sc['luna']['supported']} | {sc['sol']['supported']} | {avg['supported']} | {avg['source']:.0f} / {avg['providerInput']:.0f} / {avg['output']:.0f} | {avg['medianSeconds']:.2f} | {record['meanSessions']:.2f} |")
    c=costs["900"]["wholeOtherwiseOrdinary"]["comparedWithOrdinary"]
    rows.extend(["",f"At 900 tokens the size-only ordinary route gained {c['wins']} and lost {c['losses']} paired model/question outcomes, a {c['gainPercent']:+.1f} percentage point change. The 95% table-clustered bootstrap interval was {c['interval'][0]:+.1f} to {c['interval'][1]:+.1f}. The two tiers share the same 32 source questions.",
          "","All costs use the chosen original answer attempts and local source rendering. The calculator includes its planning turn. Times combine historical runs, and a deployed router would additionally need the local source-size check. Storing that token count by source revision and renderer version would avoid retokenizing a table on every request. The rule was devised after the original answers were graded, and has not been independently tested on another library.",
          "","[Exact answer receipts and route accounting](native-table-ordinary-5k/size-route.json) · [Original matched comparison](ordinary-vs-calculated-tables.md)"])
    reportpath=supplemental.parent/"whole-table-when-it-fits.md"
    reportpath.write_text("\n".join(rows)+"\n")
    print(reportpath, costs["900"]["wholeOtherwiseOrdinary"]["byTier"]["all"])
if __name__=="__main__":execute()
