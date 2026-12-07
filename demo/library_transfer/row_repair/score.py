"""Grade full source receipts against independent release marks and literal original row geometry."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.claim_evidence import row_continuity as geometry, score_packets as source, scoring
from demo.library_transfer.eval import study
from demo.library_transfer.row_repair import search

ORDINARY = ("flat190","near190","flat425","near425")
MEASURES = ("content","context","contentAndContinuity","eligibleAndContiguous","eligibleAndSameBlock",
            "eligibleAndCompleteRow","eligibleAndContiguousContext","eligibleAndNamedColumns")


def columns(claim, entries, cells):
    mapping = {index:by for index,_,by in scoring.targets(claim)}
    out = {}
    for i,_,_,groups in entries:
        needs = {}
        for addr, marked in groups.items():
            ids = set()
            for key,_ in marked:
                title = key.rsplit("_cell_",1)[0].removesuffix("_header")
                prefix = title+"_header_cell_"+addr[1].removeprefix("table_")+"_"
                for context in mapping[i][key]:
                    if not context.startswith(prefix):
                        continue
                    row, _, _col = context[len(prefix):].partition("_")
                    if row.isdecimal() and int(row)<addr[2]:
                        ids.add(context)
                        if context in cells:
                            actual = cells[context][0]
                            assert actual[:2]==addr[:2] and actual[2]==int(row)
            needs[addr] = sorted(ids)
        out[i] = needs
    return out


def assess(claim, packet, entries, extent, headers, cells, verified, available):
    geometry_result = geometry.continuity(packet, entries, extent)
    expected = scoring.assess(claim, verified["visible"], available)
    assert expected["contentComplete"]==geometry_result["anyAlternativeContent"]
    assert expected["withContextComplete"]==geometry_result["anyAlternativeContext"]
    alts = geometry_result["alternatives"]
    elig = [r for r in alts if r["eligible"]]
    recognized, passes = [], []
    for r in elig:
        needs = headers[r["index"]]
        have_names = all(needs.values())
        recognized.append(have_names)
        if not have_names or not r["contiguous"]:
            continue
        ok = True
        for match in r["rows"]:
            addr = tuple(match["row"])
            ok &= any(
                all(
                    h in cells and geometry.inside(cells[h][1], [(lo,hi) for doc,lo,hi in packet["blocks"][b-1]
                                                                  if doc==addr[0]])
                    for h in needs[addr]
                )
                for b in match["contiguous"]
            )
        passes.append(ok)
    return dict(
        content=expected["contentComplete"], context=expected["withContextComplete"],
        contentAndContinuity=any(a["contiguous"] for a in alts), eligibleAndContiguous=any(a["contiguous"] for a in elig),
        eligibleAndSameBlock=any(a["sameBlock"] for a in elig), eligibleAndCompleteRow=any(a["fullRow"] for a in elig),
        eligibleAndContiguousContext=any(a["contextAndContiguous"] for a in elig), eligibleAndNamedColumns=any(passes),
        allEligible=bool(elig) and len(elig)==len(alts), anyEligible=bool(elig),
        headerEligibleAll=bool(recognized) and len(elig)==len(alts) and all(recognized),
        available=expected["contentRecoverable"], ordinaryTokens=packet["sourceTokens"], lookupMs=packet["retrievalMs"],
    )


def paired(rows,metric,other):
    deltas=[]; samples=[]; rng=np.random.default_rng(923713)
    for p in "AB":
        r=[z for z in rows if z["panel"]==p]
        if not r:
            continue
        delta=np.array([int(z["views"]["intactRow"][metric])-int(z["views"][other][metric]) for z in r])
        deltas.extend(delta)
        samples.append(delta[rng.integers(0,len(r),size=(5000,len(r)))].sum(axis=1))
    d=np.array(deltas)
    return dict(wins=int((d>0).sum()),losses=int((d<0).sum()),ties=int((d==0).sum()),differencePP=round(100*d.mean(),2),
                paired95PP=np.round(100*np.quantile(sum(samples)/len(d),[.025,.975]),2).tolist())


def summarize(rows):
    agg={}
    parts=defaultdict(list)
    for r in rows:
        v=r["views"]["intactRow"]
        for pnl in ("combined",r["panel"]):
            key=f'{r["cap"]}/{pnl}/{r["cohort"]}'
            parts[key].append(r)
            if v["allEligible"]: parts[key+"/rowEligible"].append(r)
            if v["headerEligibleAll"]: parts[key+"/namedEligible"].append(r)
            if r["sentenceOnly"]: parts[key+"/sentenceOnly"].append(r)
            if v["available"]: parts[key+"/availableContent"].append(r)
            if r["trace"]["reason"]=="added intact row": parts[key+"/activated"].append(r)
    for k,rr in parts.items():
        stats={}
        for a in search.ARMS:
            vv=[r["views"][a] for r in rr]
            stats[a]={m:sum(w[m] is True for w in vv) for m in MEASURES}
            stats[a].update(meanSourceTokens=mean(v["ordinaryTokens"] for v in vv),
                            medianLookupMs=median(v["lookupMs"] for v in vv),
                            p95LookupMs=float(np.quantile([v["lookupMs"] for v in vv],.95)))
        comparisons={m:{a:paired(rr,m,a) for a in (*ORDINARY,"governing","rowIdentity")}
                     for m in ("contentAndContinuity","eligibleAndNamedColumns","content")}
        agg[k]=dict(n=len(rr),arms=stats,paired=comparisons,trigger=dict(Counter(r["trace"]["reason"] for r in rr)))
    return agg


def run():
    finished={p:study.read(search.OUT/p/"repair-search/complete.json") for p in "AB"}
    rows=[]
    for p,complete in finished.items():
        base=search.OUT/p
        data=base/"repair-search"
        assert complete["reader"]==study.filehash(search.OUT/"reader-lock.json")
        assert complete["available"]==study.filehash(data/"available.json.gz")
        available=set(source.read_gz(data/"available.json.gz"))
        projections=source.build_receipt_index(base,available)
        cells,extent=geometry.source_rows(base,projections)
        keys=study.read(base/"eval/claims.json")
        assert {k["id"] for k in keys}==set(complete["questions"])
        for published in keys:
            claim,_=source.normalized_claim(published)
            uid=claim["id"]
            path=data/(uid+".json.gz")
            assert complete["questions"][uid]==study.filehash(path)
            entries=geometry.required(claim,cells)
            names=columns(claim,entries,cells)
            kinds={scoring.content_type(x) for ev in claim["evidence"] for x in ev["content"]}
            for cap,case in source.read_gz(path)["cases"].items():
                vv={}
                for a,view in case["views"].items():
                    checked=source.verify_packet(projections,view,int(cap))
                    vv[a]=assess(claim,view,entries,extent,names,cells,checked,available)
                if case["trace"]["reason"]!="added intact row":
                    assert case["views"]["near425"]["sha256"]==case["views"]["intactRow"]["sha256"]
                rows.append(dict(id=uid,panel=p,cap=int(cap),cohort=claim["cohort"],sentenceOnly=kinds=={"sentence"},
                                 trace=case["trace"],views=vv))
    analysis=summarize(rows)
    checks={}
    for p in "AB":
        scored=analysis[f"900/{p}/natural"]["arms"]
        checks[p+"GreaterPreservedContent"]=scored["intactRow"]["contentAndContinuity"]>max(scored[a]["contentAndContinuity"] for a in ORDINARY)
    natural=analysis["900/combined/natural"]["arms"]
    checks["pooledContentSafeguard"]=natural["intactRow"]["content"]>=max(natural[a]["content"] for a in ORDINARY)
    out=search.OUT/"repair-results"
    out.mkdir(exist_ok=True)
    source.write_gz(out/"question-scores.json.gz",rows)
    study.write_once(out/"results.json",dict(
        recordHashes={str(p.relative_to(search.OUT)):study.filehash(p) for p in [
            search.OUT/"reader-lock.json", search.OUT/"libraries-lock.json",search.OUT/"selection-lock.json",
            search.OUT/"source-audit.json",*(search.OUT/p/"repair-search/complete.json" for p in "AB"),
            *(search.OUT/p/"eval/claims.json" for p in "AB"),out/"question-scores.json.gz"]},
        scorer=study.filehash(Path(__file__)), lockedSearchLoader=study.filehash(Path(__file__).with_name("run_locked.py")),
        gates=checks,promote=all(checks.values()),packets=sum(len(r["views"]) for r in rows),cohorts=analysis,
    ))
    for k in ("900/combined/natural","900/combined/same_row_content","160/combined/same_row_content"):
        s=analysis[k];print(k,s["n"],s["trigger"],[(a,w["content"],w["contentAndContinuity"],w["eligibleAndNamedColumns"])
                                                   for a,w in s["arms"].items()],flush=True)
    print(checks,flush=True)


if __name__=="__main__":
    run()
