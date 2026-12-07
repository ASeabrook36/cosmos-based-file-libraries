"""Report verified paired finished sources and all charged physical and logical model turns."""
from collections import Counter
from pathlib import Path
from statistics import mean,median

import numpy as np

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.verified_table_ops.score import equivalent,numeric_gold
from . import answers,planning,prepare

ARMS=("ordinary","visible","full")


def archived(root):
    by={}
    for p in (root/"protocol-exclusions").rglob("*.json"):
        r=study.read(p)
        key=str(p.parent.relative_to(root/"protocol-exclusions"))
        totals=by.setdefault(key,Counter())
        usage=r["usage"]
        totals.update({k:usage.get(k,0) for k in ("input_tokens","cached_input_tokens","output_tokens")})
        retained=Path(r["retainedPath"]);events=sorted(retained.glob("events-*.jsonl"))
        assert [study.filehash(f) for f in events]==r["eventHashes"]
        for f in events:
            n=f.stem.split("-")[-1]; m=retained/("attempt-"+n+".json")
            err=retained/("errors-"+n+".txt")
            totals["elapsedMs"]+=study.read(m)["elapsedMs"] if m.exists() else max(0,(f.stat().st_mtime-err.stat().st_ctime)*1000)
        totals["attempts"]+=len(events)
    for f in (root/"transport-archive").rglob("archive.json"):
        r=study.read(f);t=by.setdefault(r["case"],Counter());t["attempts"]+=r["attempts"];t["elapsedMs"]+=r["elapsedMs"]
    return by


def usage(root,case,arch):
    r=study.read(root/"sessions"/case/"receipt.json")
    v=Counter({k:r["usage"].get(k,0) for k in ("input_tokens","cached_input_tokens","output_tokens")})
    v["attempts"]=len(r["attempts"]);v["elapsedMs"]=sum(x["elapsedMs"] for x in r["attempts"]);v.update(arch.get(case,{}))
    return v


def load(only_complete=True):
    root=prepare.OUT; qs=planning.inventory()
    ref={r["id"]:r["answer"] for p in "AB" for r in study.read(root/p/"eval/answers.json")}
    arch=archived(root)
    grades=study.read(root/"final-grades.json")["rows"] if (root/"final-grades.json").exists() else {}
    paths={u:[] for u in qs}
    for path in (root/"responses").rglob("*.json"):
        r=study.read(path);paths[r["id"]].append((path,r))
    if only_complete:
        order=list(dict.fromkeys(x[0] for x in answers.jobs(qs)))
        groups=[order[i:i+4] for i in range(0,len(order),4)]
        keep={u for g in groups if all(len(paths[key])==12 for key in g) for u in g}
        assert len(keep)%4==0
    else:keep=set(qs)
    rows=[]
    for uid in keep:
        q=qs[uid]
        for path,r in paths[uid]:
            pi=r["planReceipt"];resources=usage(root,r["receipt"],arch)
            if pi:resources.update(usage(root,pi,arch))
            bank=search.load(root/"native-openings"/(uid+"-"+r["tier"]+".json.gz"))[str(r["cap"])][r["arm"]]
            assert bank["source"]["sha256"]==r["sourceDigest"]
            d=r["decision"];exact=(d["status"]=="answer" and equivalent(d["values"],ref[uid]))
            grade=grades.get(str(path.relative_to(root)))
            if grade is not None:assert grade["exact"]==exact
            physically=bank.get("result") or {}
            declared=physically.get("receipt",{});costMs=bank["source"].get("retrievalMs",0)+bank["serviceMs"]
            rows.append(dict(id=uid,panel=q["panel"],cohort=q["cohort"],tier=r["tier"],cap=r["cap"],arm=r["arm"],
                exact=exact,supported=grade["supported"] if grade else None,numeric=numeric_gold(ref[uid]),
                modelAbstained=d["status"]!="answer",sourceTokens=r["sourceTokens"],finalSource=bank["source"]["tokens"],
                previewTokens=bank["planSourceTokens"],calls=r["toolCalls"],completeCalculation=physically.get("certificate",False),
                calculatorMatched=equivalent(physically.get("answer"),ref[uid]),checkedSourceRows=len(declared.get("inspectedRows",[])),
                inputCells=len(declared.get("inputCells",[])),localMs=costMs,seconds=(resources["elapsedMs"]+costMs)/1000,
                modelSessions=1+bool(pi),physicalFinal=r["receipt"],physicalPlan=pi,**resources))
    return sorted(rows,key=lambda r:(r["panel"],r["id"],r["tier"],r["cap"],r["arm"]))


def metrics(ss):
    return dict(n=len(ss),exact=sum(r["exact"] for r in ss),supported=(sum(r["supported"] for r in ss) if all(r["supported"] is not None for r in ss) else None),
                **{k:round(mean(r[k] for r in ss),2) for k in ("sourceTokens","finalSource","previewTokens","input_tokens","cached_input_tokens","output_tokens","modelSessions","calls","localMs")},
                medianSeconds=round(median(r["seconds"] for r in ss),2),meanSeconds=round(mean(r["seconds"] for r in ss),2),
                retries=sum(r["attempts"]-r["modelSessions"] for r in ss),
                completeCalculations=sum(r["completeCalculation"] for r in ss),correctCalculatorValues=sum(r["calculatorMatched"] for r in ss),
                abstentions=sum(r["modelAbstained"] for r in ss))


def compare(ss,control,metric):
    by={}
    for r in ss:by.setdefault((r["id"],r["tier"]),{})[r["arm"]]=r
    groups={};win=loss=0
    for (uid,t),arms in by.items():
        a,b=arms["full"][metric],arms[control][metric]
        if a is None or b is None:return None
        delta=int(a)-int(b); win+=delta>0;loss+=delta<0
        r=arms["full"]; groups.setdefault((r["panel"],r["cohort"]),{}).setdefault(uid,[]).append(delta)
    rng=np.random.default_rng(486903); dist=np.zeros(4000)
    for values in groups.values():
        x=np.array([sum(v) for v in values.values()]);dist+=x[rng.integers(len(x),size=(4000,len(x)))].sum(axis=1)
    n=len(by)
    interval=([round(float(v),2) for v in np.quantile(100*dist/n,[.025,.975])]
              if all(len(v)>1 for v in groups.values()) else None)
    return dict(n=n,wins=win,losses=loss,gainPP=round(100*(win-loss)/n,2),interval95PP=interval)


def report():
    root=prepare.OUT;rows=load()
    if not rows:return
    n=len({r["id"] for r in rows});fullgrade=(root/"final-grades.json").exists()
    groups={}
    for cap in (160,900):
        for panel in ("both","A","B"):
            for cohort in ("all","natural","quantity_wording","numeric"):
                for tier in ("both",*study.native.MODELS):
                    ss=[r for r in rows if r["cap"]==cap and (panel=="both" or r["panel"]==panel)
                        and (cohort=="all" or r["cohort"]==cohort or (cohort=="numeric" and r["numeric"]))
                        and (tier=="both" or r["tier"]==tier)]
                    if not ss:continue
                    groups[f"{cap}/{panel}/{cohort}/{tier}"]=dict(
                         arms={a:metrics([r for r in ss if r["arm"]==a]) for a in ARMS},
                         paired={b:{m:compare(ss,b,m) for m in ("exact","supported")} for b in ("ordinary","visible")})
    costs={}
    arch=archived(root)
    for p in (root/"sessions").rglob("receipt.json"):
        case=str(p.parent.relative_to(root/"sessions")); k=case.split("/")[0]; c=costs.setdefault(k,Counter())
        c.update(usage(root,case,arch));c["uniqueSessions"]+=1
    local=study.read(root/"local-start-archive.json") if (root/"local-start-archive.json").exists() else {}
    physicalNote="Physical-stage totals are cumulative at this snapshot; logical method costs charge its plan on each two-stage request. Native input includes cached input. Time includes retries. Source and host tokens are counted separately."
    decision={}
    for cap in (160,900):
        both=groups[f"{cap}/both/all/both"]["paired"]
        decision[str(cap)]=bool(n==32 and all(both[a]["exact"]["gainPP"]>=5 and all(
            groups[f"{cap}/{p}/all/both"]["paired"][a]["exact"]["gainPP"]>0 for p in "AB") for a in ("visible","ordinary")))
    record=dict(files=n,complete=n==32,grading=fullgrade,groups=groups,rows=rows,physical=costs,localLaunch=local,decision=decision)
    dest=root/"reports";dest.mkdir(exist_ok=True)
    name=f"{n:02d}-"+("supported" if fullgrade else "denotations")
    if (dest/(name+".json")).exists():return
    study.write_once(dest/(name+".json"),record)
    report=["# Native table action on independent human questions",f"These comparisons include {n} distinct completed source tables, with four balanced sources per block. Each has two actual answering model tiers, two source caps and three paths. Whole-table and visible-only calculations use identical native choices. All 32 source items were frozen before answering. "
            "The ordinary reader saw its bounded header preview plus ranked original compact passages and a neighbor in one turn. The tool paths first let that native model choose an action from the preview, then passed the service result and ordinary fill to the same tier in a fresh final context. The preview was charged within the cumulative source allowance once. The complete input receipt is retained for reopening. "
            "Published-denotation exact scores count missing or nonmatching answers as unsuccessful. Source-support counts require an exact answer and blind approval of the visible evidence and citations."]
    for cap in (160,900):
        report.append(f"## {cap} total source tokens")
        if n==32:
            report.append("The prespecified exact-answer condition "+("passed." if decision[str(cap)] else "did not pass.")+
                          " It requires a positive difference from both controls in each independent panel and at least five pooled percentage points against each control.")
        report.append(table(["Tier","Reader","Exact / questions","Source-supported","Mean model-visible source","Mean input / cached / output","Median seconds","Mean native turns","Tool executions"],[
            [t,a,f"{m['exact']}/{m['n']}",m["supported"] if fullgrade else "pending",m["sourceTokens"],f"{m['input_tokens']} / {m['cached_input_tokens']} / {m['output_tokens']}",m["medianSeconds"],m["modelSessions"],m["calls"]]
            for t in (*study.native.MODELS,"both") for a,m in groups[f"{cap}/both/all/{t}"]["arms"].items()]))
        report.append(table(["Population","Full table vs","Endpoint","Wins","Losses","Change, pp","95% table interval, pp"],[
            [f"{p}/{c}",a,k,m["wins"],m["losses"],m["gainPP"],m["interval95PP"]]
            for p,c in (("both","all"),("A","all"),("B","all"),("both","natural"),("both","quantity_wording"),("both","numeric"))
            if f"{cap}/{p}/{c}/both" in groups for a,mm in groups[f"{cap}/{p}/{c}/both"]["paired"].items() for k,m in mm.items() if m]))
    report.append(table(["Stage","Physical sessions","Provider attempts","Input","Cached","Output","Sum seconds"],
                       [[k,v["uniqueSessions"],v["attempts"],v["input_tokens"],v["cached_input_tokens"],v["output_tokens"],round(v["elapsedMs"]/1000,2)] for k,v in sorted(costs.items())]))
    report.append(physicalNote+" Three local CLI startup failures ended before any native events saw a prompt; their exact elapsed time is recorded separately. "
                  "The reserve consists of new known-table Wikipedia questions, with half selected by quantity-related wording. It does not estimate the prevalence of table aggregation in general file libraries.")
    if n==32:
        report.append("The initial preview appeared only during its first planning turn in both tool paths. The fresh final call received the chosen operation, service response and ordinary fill. The ordinary reader received the preview once within its sole call. All source allowances were cumulative. Actual procedure and charge accounting are frozen in the answer lock. [Independent operation-intent audit](../independent-plan-audit/review.json) · [Eight independent original source/reference checks](../reference-audit/review.json)")
    (dest/(name+".md")).write_text("\n\n".join(report)+"\n")


if __name__=="__main__":report()
