"""Paired offline answer, citation, source and cost results from two frozen native readers."""
import argparse
import collections
import json
import statistics

import numpy as np

from demo.library_transfer.eval import study

from . import offline
from .offline_study import ARMS


def aggregate(rows):
    return dict(n=len(rows),fullySupported=sum(r["supported"] for r in rows),
                sourceComplete=sum(r["sourceFull"] for r in rows),
                exactOfficial=sum(r["exact"] for r in rows),
                equivalentOfficial=sum(r["official"] for r in rows),
                fullOfficialAndSupported=sum(r["supported"] and r["official"] for r in rows),
                completeCitations=sum(r["cited"] and r["allIDsCited"] is True for r in rows),
                validHandles=sum(r["cited"] for r in rows),
                assertedWrong=sum(r["error"] for r in rows),withheld=sum(not r["answered"] for r in rows),
                unresolved=sum(r["unresolved"] for r in rows),malformed=sum(r["malformed"] for r in rows),
                unboundSourceKeys=sum(not r["allIDsBound"] for r in rows),
                meanSourceTokens=statistics.mean(r["sourceTokens"] for r in rows),
                meanModelInputTokens=statistics.mean(r["tokensIn"] for r in rows),
                meanModelOutputTokens=statistics.mean(r["tokensOut"] for r in rows),
                meanSeconds=statistics.mean(r["seconds"] for r in rows),
                medianSeconds=statistics.median(r["seconds"] for r in rows),
                p95Seconds=float(np.quantile([r["seconds"] for r in rows],.95)))


def paired(rows):
    levels=collections.defaultdict(dict)
    for r in rows:
        levels[r["panel"],r["scenario"],r["id"],r["tier"]][r["arm"]]=r
    if not all(set(v)==set(ARMS) for v in levels.values()):
        return {}
    metrics=("supported","sourceFull","official","error","tokensIn","tokensOut","seconds")
    fields={}
    rng=np.random.default_rng(415372)
    cluster_by_panel=collections.defaultdict(set)
    group_keys=sorted({k[:2] for k in levels})
    ix={k:j for j,k in enumerate(group_keys)}
    for k in group_keys:
        cluster_by_panel[k[0]].add(ix[k])
    # Stratify by persona. A source scenario can contribute multiple questions/two tiers;
    # keep their joint observations intact in every draw.
    sample=[]
    for panel,indices in sorted(cluster_by_panel.items()):
        inds=sorted(indices)
        sample.append(rng.choice(inds,size=(10000,len(inds)),replace=True))
    draws=np.concatenate(sample,axis=1)
    n_by=np.zeros(len(ix))
    for k in levels:
        n_by[ix[k[:2]]]+=1
    denominators=n_by[draws].sum(axis=1)
    for metric in metrics:
        v=np.zeros((len(ix),len(ARMS)))
        for k,z in levels.items():
            v[ix[k[:2]]]+=np.asarray([z[a][metric] for a in ARMS])
        means=v.sum(axis=0)/n_by.sum()
        boot=v[draws].sum(axis=1)/denominators[:,None]
        higher=metric in ("supported","official","sourceFull")
        bench=np.argmax(means[:2]) if higher else np.argmin(means[:2])
        choose=np.max if higher else np.min
        diff=boot[:,2]-choose(boot[:,:2],axis=1)
        fields[metric]=dict(difference=float(means[2]-means[bench]),best=ARMS[bench],
                            percentile95=[float(x) for x in np.quantile(diff,[.025,.975])],
                            againstFlat=float(means[2]-means[0]),againstNear=float(means[2]-means[1]))
    return dict(clusters=len(ix),pairs=len(levels),repetitions=10000,metrics=fields)


def results(stage,mode):
    root=offline.OUT/stage
    pre=root/"evaluator"
    logical=study.read(pre/(mode+"-logical.json"))
    complete=study.read(pre/(mode+"-completed.json"))
    assert complete["seal"]==study.filehash(pre/(mode+"-seal.json"))
    sample=study.read(root/"sample.json")
    sc={(p,r["id"]):r["scenario"] for p,rs in sample["panels"].items() for r in rs}
    for r in logical:
        f=pre/"judgments"/(r["card"]+".json")
        assert complete["judgments"][r["card"]]==study.filehash(f)
        g=study.read(f)["answer"] or {}
        r.update(scenario=sc[r["panel"],r["id"]],sourceFull=bool(r["cited"] and g.get("sourceAnswer")=="full"),
                 error=g.get("assertedError")=="yes",unresolved=g.get("sourceAnswer")=="unresolved" or not bool(g),
                 official=g.get("referenceAgreement")=="yes")
        r["supported"]=bool(r["answered"] and r["sourceFull"] and r["allIDsCited"] is True)
    active={(r["panel"],r["id"]) for r in logical if r["arm"]=="agent" and r["activated"]}
    groups={"all":logical,"activated":[r for r in logical if (r["panel"],r["id"]) in active],
            "fallback":[r for r in logical if (r["panel"],r["id"]) not in active]}
    groups.update({k:[r for r in logical if r["tier"]==k] for k in offline.MODELS})
    groups.update({k:[r for r in logical if r["panel"]==k] for k in sample["panels"]})
    for p in sample["panels"]:
        for tier in offline.MODELS:
            groups[p+"/"+tier]=[r for r in logical if r["panel"]==p and r["tier"]==tier]
    totals={}
    comparisons={}
    for key,rs in groups.items():
        if rs:
            totals[key]={a:aggregate([r for r in rs if r["arm"]==a]) for a in dict.fromkeys(r["arm"] for r in rs)}
            comparisons[key]=paired(rs)
    study.write_once(pre/(mode+"-scored.json"),logical)
    study.write_once(root/(mode+"-results.json"),dict(groups=totals,paired=comparisons,
                activatedQuestions=len(active),modelGradeBound=len(complete["judgments"])))
    lines=["# Offline workspace answer comparison","",
           "The two Qwen2.5 readers answered the same sampled questions with up to 1,900 source tokens per condition. "
           "Each exact question and set of printed sources was answered once per reader. The structured arm reused "
           "the ordinary answer whenever its actual evidence was identical. A separate blind Qwen2.5 7B pass read "
           "the proposed answer and only its cited excerpts. This same-family judge provides a model assessment.",
           "",f"{len(sc)} questions were sampled. The verified operation appeared on {len(active)}. "
           f"Source-grounded grades used {len(complete['judgments'])} distinct masked answer cards.",
           "","| Group | Reader | Supported / attempted | Original evidence full | Reference equivalent | Confident error¹ | Withheld | Input + output tokens² | Seconds² |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key,arms in totals.items():
        if "/" in key:
            continue
        for arm,m in arms.items():
            lines.append(f"| {key} | {arm} | {m['fullySupported']}/{m['n']} | {m['sourceComplete']} | {m['equivalentOfficial']} | "
                         f"{m['assertedWrong']} | {m['withheld']} | {m['meanModelInputTokens']:.0f} + {m['meanModelOutputTokens']:.0f} | {m['meanSeconds']:.2f} |")
    lines.extend(["","Fully supported requires a complete asserted answer, full support from its actually cited excerpts, valid "
                  "source handles and coverage of every required, verifiably mapped original file. Original evidence full omits the "
                  "benchmark-file and asserted-status tests. ¹ Includes asserted material errors in qualified answers. "
                  "² Arithmetic mean per answer, including prompt preparation inside llama.cpp and decoding. "
                  "The recorded time excludes indexing and retrieval. Timings reflect this machine under concurrent workload. "
                  "Complete results include the median, p95, source-token counts and 10,000 paired source-scenario bootstrap resamples.",
                  "", "[Per-question grades, scopes and costs](evaluator/"+mode+"-scored.json) · [Paired end-to-end metrics]("+mode+"-results.json)",""])
    (root/(mode+"-readout.md")).write_text("\n".join(lines))
    print(json.dumps({"stage":stage,"n":len(sc),"active":len(active),"all":totals["all"]},indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage");p.add_argument("mode",choices=["all","ordinary"])
    a=p.parse_args();results(a.stage,a.mode)
