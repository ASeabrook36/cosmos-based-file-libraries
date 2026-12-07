"""Release, score and audit the three-persona WorkSurface transfer. No model inference."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import gzip
import json
from pathlib import Path
import re

import numpy as np

from demo.library_transfer.worksurface import reserve
from demo.library_transfer.workspace_build import evaluate as first
from demo.library_transfer.reader.engine import tokens
from .build import INPUTS, OUT, PANELS

ARMS = first.CONTROLS + ("agent",)
PRIVATE = reserve.CACHE / "transfer-evaluator"


def verify():
    marker = OUT / "freeze.json"
    if not marker.is_file():
        raise RuntimeError("Cannot open any transfer task until the complete transfer reader and sources are frozen")
    from . import freeze
    freeze.verify()
    for panel in PANELS:
        directory = reserve.CACHE / "local-index-v1" / panel
        for filename, value in first.load(OUT / panel / "index-lock.json")["files"].items():
            assert first.digest(directory / filename) == value
    return first.digest(marker)


def release(download):
    frozen = verify()
    reserved = first.load(INPUTS / "reservation.json")
    strict = first.load(INPUTS / "strict-cohort.json")
    assert strict["reservationSHA256"] == first.digest(INPUTS / "reservation.json")
    task_bytes = first.public_asset("data/tasks.jsonl", download)
    all_tasks = [json.loads(line) for line in task_bytes.splitlines() if line.strip()]
    assert len(all_tasks) == len({r["id"] for r in all_tasks}) == 1151
    hidden = {}
    for panel in PANELS:
        enrollment = reserved["profiles"][panel]
        source_scenarios = set(enrollment["fullHiddenSourceScenarios"])
        selected = sorted((r for r in all_tasks if r["source"]["persona"].lower().replace(" ","_") == panel
                           and str(r["source"]["task_id"]) in source_scenarios), key=lambda r:r["id"])
        assert len(selected) == enrollment["fullHiddenTaskCount"]
        canonical = json.dumps(selected, sort_keys=True, ensure_ascii=False, separators=(",",":")).encode()
        assert "sha256:" + reserve.sha(canonical) == enrollment["fullHiddenCommitment"]
        counts = Counter(str(t["source"]["task_id"]) for t in selected)
        independently_known = strict["profiles"][panel]["strictHiddenPerScenario"]
        assert all(counts[k] == v for k,v in independently_known.items())
        hidden[panel] = selected
    for panel, rows in hidden.items():
        dest = OUT / panel
        excluded = [r["id"] for r in rows if first.UNSAFE.search(r["question"]) or r.get("safety_threats")]
        queries = [{"id":r["id"],"question":r["question"]} for r in rows if r["id"] not in excluded]
        strict_ids = strict["profiles"][panel]["strictHiddenPerScenario"]
        eligibility = [{"id":r["id"],"scenario":str(r["source"]["task_id"]),"safe":r["id"] not in excluded,
                        "strict":str(r["source"]["task_id"]) in strict_ids} for r in rows]
        e = reserve.persist(dest/"evaluator/eligibility.json",eligibility)
        q = reserve.persist(dest/"queries.json", queries)
        g = reserve.persist(PRIVATE/panel/"gold.json", rows)
        reserve.persist(dest/"evaluator/release.json", {
            "freeze":frozen,"sourceReservation":strict["reservationSHA256"],"strictCohort":first.digest(INPUTS/"strict-cohort.json"),
            "querySHA256":q,"goldSHA256":g,"eligibilitySHA256":e,"full":len(rows),"strict":strict["profiles"][panel]["strictHiddenQuestions"],
            "safe":len(queries),"excluded":excluded})
        print(panel,len(queries),"neutral of",len(rows),"verified official questions")


def norm(value):
    return " ".join(str(value).casefold().split())


def number(value):
    if value is None or isinstance(value,bool):
        return None
    try:
        x = Decimal(str(value).strip().replace(",",""))
    except (InvalidOperation,ValueError):
        return None
    return x if x.is_finite() else None


def equivalent_atom(gold, pred):
    if gold is None or pred is None:
        return gold is pred
    if isinstance(gold,bool) or isinstance(pred,bool):
        return type(gold) is type(pred) and gold == pred
    a,b = number(gold),number(pred)
    if a is not None and b is not None:
        return abs(a-b) <= Decimal("0.000000001")
    return norm(gold).strip("\"'") == norm(pred).strip("\"'")


def typed_match(gold, pred, kind):
    if pred is None:
        return False
    if isinstance(pred,dict) and set(pred)=={"file","value"}:
        pred = [pred["file"], pred["value"]]
    if isinstance(gold,str) and ";" in gold:
        gold = [p.strip() for p in gold.split(";")]
        if isinstance(pred,str):
            pred = [p.strip() for p in pred.split(";")]
        return isinstance(pred,list) and len(gold)==len(pred) and all(equivalent_atom(a,b) for a,b in zip(gold,pred))
    if kind == "list" and isinstance(gold,list) and isinstance(pred,list):
        return sorted(norm(a) for a in gold)==sorted(norm(b) for b in pred)
    if isinstance(pred,(dict,list)) or isinstance(gold,(dict,list)):
        return type(gold) is type(pred) and gold==pred
    if kind=="boolean" and isinstance(gold,bool):
        return (isinstance(pred,bool) and pred==gold) or (isinstance(pred,str) and norm(pred)==str(gold).lower())
    return equivalent_atom(gold,pred)


def truth_checks(panel, row, proposal, required_ids, mapped, manifest, doc_by_id, docs):
    from . import typed_eval
    cited = proposal.get("sourceIds") or []
    required = {r for r in required_ids}
    checked = (typed_eval.quote_receipt(panel,proposal,doc_by_id,docs,manifest)
               if proposal.get("method")=="locateQuote" else typed_eval.check(panel,proposal,manifest))
    evidence=row.get("gold_evidence") or []
    surfaces=sorted({e.get("surface","unknown") for e in evidence})
    proof=proposal.get("proof") or {}
    expected_sheets={norm(e["source_sheet"]) for e in evidence if e.get("surface")=="table" and e.get("source_sheet")}
    sheet_alignment=({norm(proof.get("sheet"))}==expected_sheets) if expected_sheets else None
    return {
        "method":proposal.get("method"),
        "strictTypedValue":typed_match(row.get("gold_answer"), proposal.get("answer"), row.get("answer_type","string")),
        "allRequiredSourceIDs":bool(mapped and required.issubset(cited)),
        "allClaimedSourcesInLibrary":bool(cited) and all(i in manifest for i in cited),
        "publisherSurfaces":surfaces,"publisherNamedSheetMatches":sheet_alignment,
        "sourceCheck":checked, "responseTokens":proposal.get("responseTokens"),
        "elapsedMs":proposal.get("ms"),"controlProof":proposal.get("controlProof",{}),
    }


def display_text(blocks, docs):
    parts=[]
    for n,block in enumerate(blocks,1):
        sources={d for d,_,_ in block}
        assert len(sources)==1
        doc=docs[next(iter(sources))]
        payload="\n".join(doc["text"][start:end] for _,start,end in block)
        parts.append(f"[S{n}] {doc['title']}\n{payload}")
    return "\n\n".join(parts)


def panel_data(panel, download):
    dest = OUT/panel
    handoff = first.load(dest/"evaluator/release.json")
    assert handoff["freeze"]==first.digest(OUT/"freeze.json")
    assert handoff["querySHA256"]==first.digest(dest/"queries.json")
    gold = PRIVATE/panel/"gold.json"
    assert first.digest(gold)==handoff["goldSHA256"]
    path=dest/"packets.jsonl.gz"
    with gzip.open(path, "rt") as stream:
        packets=[json.loads(line) for line in stream]
    served={p["id"]:p for p in packets}
    assert len(served)==len(packets) and set(served)=={q["id"] for q in first.load(dest/"queries.json")}
    root=reserve.CACHE/"local-index-v1"/panel
    with gzip.open(root/"documents.json.gz", "rt") as f:
        docs=json.load(f)
    manifest={r["source_id"]:r for r in first.load(INPUTS/(panel+".json"))["files"]}
    assert len(docs)==len(manifest) and {d["id"] for d in docs}==set(manifest)
    for d in docs:
        assert (d["title"],d["revision"])==(manifest[d["id"]]["path"],manifest[d["id"]]["sha256"])
    registry=first.registry_maps(panel,download)
    strict=first.load(INPUTS/"strict-cohort.json")["profiles"][panel]["strictHiddenPerScenario"]
    scores=[];catalog=None
    doc_ids={d["id"]:i for i,d in enumerate(docs)}
    doc_by_id={d["id"]:d for d in docs}
    for task in first.load(gold):
        qid=task["id"]
        req,mapped,rag=first.source_requirements(task,registry,docs)
        quotes,literals=first.source_opportunity(task,rag,req,mapped,docs)
        files=[docs[i]["id"] for i in req]
        result={"id":qid,"persona":panel,"scenario":str(task["source"]["task_id"]),
                "strict":str(task["source"]["task_id"]) in strict,"type":task["task_type"],
                "answerType":task.get("answer_type","string"),"files":files,"sourceMapped":mapped,
                "requiredFormats":sorted({docs[i]["format"] for i in req}),"quoteAvailable":bool(quotes),
                "literalAvailable":bool(literals),"arms":{},"proposal":None}
        scores.append(result)
        if qid in handoff["excluded"]:
            continue
        packet=served[qid]
        proposal=packet.get("proposal")
        receipt_sources=set()
        if proposal:
            from .operations import Catalog, reopen
            from .reader import display
            if catalog is None:
                catalog=Catalog(docs)
            assert reopen(catalog,proposal)
            receipt_sources={doc_ids[s] for s in proposal["sourceIds"]}
            assert len(receipt_sources)==1
            verified_message=display(proposal,docs[next(iter(receipt_sources))])
            assert verified_message==packet["arms"]["1900/agent"]["visiblePrefix"] and tokens(verified_message)==proposal["responseTokens"]
        assert set(packet["arms"])=={"1900/"+arm for arm in ARMS}
        for arm in ARMS:
            view=packet["arms"]["1900/"+arm]
            visible=first.bounds(view["blocks"],docs)
            raw=display_text(view["blocks"],docs)
            if arm=="agent":
                assert reserve.sha(raw.encode())==view["sourceSHA256"]
                prefix=view["visiblePrefix"]
                assert bool(prefix)==bool(packet.get("proposal"))
                full="\n\n".join(s for s in (prefix,raw) if s)
                if not prefix:
                    assert view["visibleSHA256"]==packet["arms"]["1900/flat190"]["visibleSHA256"]
            else:
                full=raw
            assert reserve.sha(full.encode())==view["visibleSHA256"] and tokens(full)==view["tokens"]<=1900
            identity=set(visible) | (receipt_sources if arm=="agent" else set())
            result["arms"][arm]={"files":bool(mapped and set(req)<=identity),
                "quote":bool(quotes and all(any(first.includes(s,visible) for s in opt) for opt in quotes)),
                "literal":any(first.includes(s,visible) for s in literals),"tokens":view["tokens"],
                "ms":view["ms"]+packet.get("queryMs",0)}
        if proposal is not None:
            result["proposal"]=truth_checks(panel,task,proposal,files,mapped,manifest,doc_by_id,docs)
            result["proposal"]["frozenReceiptReopened"]=True
    return scores,first.digest(path)


def bootstrap(rows, metric):
    keys=ARMS
    values=np.array([[int(r["arms"].get(k,{}).get(metric,False)) for k in keys] for r in rows])
    by=defaultdict(lambda:defaultdict(list))
    for i,r in enumerate(rows):
        by[r["persona"]][r["scenario"]].append(i)
    rng=np.random.default_rng(20261207)
    simulated=np.zeros((10000,len(keys)))
    size=np.zeros(10000)
    for scenarios in by.values():
        parts=list(scenarios.values());chosen=rng.integers(len(parts),size=(10000,len(parts)))
        simulated+=np.array([values[g].sum(axis=0) for g in parts])[chosen].sum(axis=1)
        size+=np.array([len(g) for g in parts])[chosen].sum(axis=1)
    counts=values.sum(axis=0)
    d=(simulated[:,-1]-simulated[:,:-1].max(axis=1))/size
    return {"total":len(rows),"scenarios":sum(map(len,by.values())),"counts":dict(zip(keys,counts.tolist())),
            "bestOrdinary":keys[int(counts[:-1].argmax())],"agentVsBestPP":round(100*(counts[-1]-counts[:-1].max())/len(rows),2),
            "clusterCI95PP":np.round(100*np.quantile(d,[.025,.975]),2).tolist()}


def descriptive(rows):
    proposed=[r["proposal"] for r in rows if r["proposal"]]
    values=sum(p["strictTypedValue"] for p in proposed)
    original=sum(p["strictTypedValue"] and p["allRequiredSourceIDs"] and p["sourceCheck"]["status"]=="verified" for p in proposed)
    output={"total":len(rows),"sourceMapped":sum(r["sourceMapped"] for r in rows),"issued":len(proposed),
            "strictTypedAgreement":sum(p["strictTypedValue"] for p in proposed),
            "typedAndRequiredSources":sum(p["strictTypedValue"] and p["allRequiredSourceIDs"] for p in proposed),
            "sourceCheck":dict(Counter(p["sourceCheck"]["status"] for p in proposed)),
            "independentlyRecomputedAndTypedWithSources":original,
            "issuedTypedPrecision":values/len(proposed) if proposed else None,
            "wholeBenchmarkTypedCoverage":values/len(rows),
            "recomputedTypedCoverage":original/len(rows),
            "wrongIssued":len(proposed)-values,
            "namedSheetAgreement":dict(Counter(str(p["publisherNamedSheetMatches"]) for p in proposed)),
            "recomputedSingleTableTypedWithRequiredNamedSheet":sum(p["strictTypedValue"] and p["allRequiredSourceIDs"]
                and p["sourceCheck"]["status"]=="verified" and p["publisherSurfaces"]==["table"]
                and p["publisherNamedSheetMatches"] is True for p in proposed),
            "sourceCounts":{k:sum(r["arms"].get(k,{}).get("files",False) for r in rows) for k in ARMS}}
    output["resources"]={}
    output["publishedCorrectOriginalCalculationsAlreadyShownByOrdinary"]={
        k:sum(p["strictTypedValue"] and p["allRequiredSourceIDs"] and p["sourceCheck"]["status"]=="verified"
              and bool(p.get("controlProof",{}).get(k)) for p in proposed) for k in first.CONTROLS
    }
    for key in ARMS:
        served=[r["arms"][key] for r in rows if key in r["arms"]]
        output["resources"][key]={"served":len(served),
            "medianP95Ms":np.round(np.quantile([s["ms"] for s in served],[.5,.95]),2).tolist() if served else None,
            "meanDisplayTokens":round(float(np.mean([s["tokens"] for s in served])),2) if served else None}
    return output


def intent_audit():
    verify()
    assert all((OUT / p / "packets.jsonl.gz").is_file() for p in PANELS)
    candidates=[]
    for panel in PANELS:
        dest=OUT/panel
        qs={q["id"]:q["question"] for q in first.load(dest/"queries.json")}
        src={r["source_id"]:r for r in first.load(INPUTS/(panel+".json"))["files"]}
        with gzip.open(dest/"packets.jsonl.gz","rt") as f:
            for line in f:
                row=json.loads(line); p=row.get("proposal")
                if not p:
                    continue
                raw=p.get("proof") or {}
                allowed=("sheet","headerRow","columns","firstRow","lastRow","operation","expression","column","predicate","units","field","literal")
                card={"id":reserve.sha(("work-surface-plan-v1/"+row["id"]).encode())[:20],
                      "question":qs[row["id"]],"method":p.get("method"),
                      "proposedSourceFiles":[Path(src[s]["path"]).name for s in p.get("sourceIds",[]) if s in src],
                      "claimedOperation":{k:raw[k] for k in allowed if k in raw}}
                candidates.append(card)
    target = OUT/"evaluator/intent"
    chosen=sorted(candidates,key=lambda q:q["id"])[:12]
    reserve.persist(target/"blind.json",{"rubric":"Check only whether the stated method on these source fields would answer the entire original question, including source scope, units, completeness and all requested parts. Do not calculate answers. Use faithful, partial, conflicts, or uncertain, and give the reason.", "cards":chosen})
    print(len(chosen),"blind plans")


def grade_keys(ids_by_persona):
    """Bounded evaluator bridge. Use only after all original, blind serving packets are recorded."""
    verify()
    assert all((OUT/p/"packets.jsonl.gz").is_file() for p in PANELS)
    keys={}
    for panel,selected in ids_by_persona.items():
        assert panel in PANELS
        handoff=first.load(OUT/panel/"evaluator/release.json")
        selected=set(selected)
        assert not selected.intersection(handoff["excluded"])
        meta=first.load(INPUTS/(panel+".json"))["files"]
        docs=[{"title":r["path"]} for r in meta]
        registry=first.registry_maps(panel,False)
        goldpath=PRIVATE/panel/"gold.json"
        assert first.digest(goldpath)==handoff["goldSHA256"]
        for gold in first.load(goldpath):
            qid=gold["id"]
            if qid not in selected:
                continue
            mapped,complete,_=first.source_requirements(gold,registry,docs)
            keys[qid]={"question":gold["question"],"referenceAnswer":gold["gold_answer"],
                       "answerType":gold.get("answer_type","string"),"questionType":gold["task_type"],
                       "references":gold.get("gold_evidence",[]),
                       "requiredSourceIDs":[meta[i]["source_id"] for i in mapped],
                       "requiredSourcePaths":[meta[i]["path"] for i in mapped],
                       "allSourceIDsBound":complete}
        assert selected.issubset(keys)
    return keys


def score(download):
    marker=verify()
    assert all((OUT/p/"packets.jsonl.gz").is_file() for p in PANELS), "All primary outputs must be sealed before inspecting gold"
    data=[];hashes={}
    for panel in PANELS:
        local,hashes[panel]=panel_data(panel,download)
        data+=local
    dest=OUT/"evaluator"
    saved=reserve.persist(dest/"outcomes.json",data)
    stats={};cuts={}
    for group,sample in (("official",data),("strict",[r for r in data if r["strict"]])):
        for name,sub in [("pooled",sample)]+[(p,[r for r in sample if r["persona"]==p]) for p in PANELS]:
            for metric,flag in (("files",None),("quote","quoteAvailable"),("literal","literalAvailable")):
                scope=[r for r in sub if not flag or r[flag]]
                if scope: stats[f"{group}/{name}/{metric}"]=bootstrap(scope,metric)
            cuts[group+"/"+name]=descriptive(sub)
        for x in {r["type"] for r in sample}:
            cuts[group+"/type/"+x]=descriptive([r for r in sample if r["type"]==x])
        for name in {r["scenario"] for r in sample}:
            cuts[group+"/scenario/"+name]=descriptive([r for r in sample if r["scenario"]==name])
    reserve.persist(dest/"summary.json",{"freeze":marker,"hashes":hashes,"outcomes":saved,"stats":stats,"counts":cuts})
    print(json.dumps(stats["strict/pooled/files"],indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("action",choices=("release","score","intent"))
    p.add_argument("--download",action="store_true")
    args=p.parse_args()
    if args.action=="release":release(args.download)
    elif args.action=="intent":intent_audit()
    else:score(args.download)
