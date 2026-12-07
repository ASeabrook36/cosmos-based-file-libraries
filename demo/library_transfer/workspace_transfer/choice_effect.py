"""Paired source-scenario analysis of original and valid-action-constrained local readers."""
import argparse
import gzip
import json
import statistics
from collections import Counter, defaultdict

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import sha,wire
from demo.library_transfer.reader.engine import tokens


def metrics(r):
    usage=r["usage"]
    return np.array([int(r["supported"]),int(r["validAction"]),int(r["error"]),
                     usage["prompt_tokens"],usage["completion_tokens"],usage["total_tokens"],
                     r["seconds"],r["calls"]],dtype=float)


NAMES=("supported","valid","assertedError","inputTokens","outputTokens","totalTokens","seconds","calls")


def summary(rows):
    result={k:float(v) for k,v in zip(NAMES,np.mean([metrics(r) for r in rows],axis=0))}
    return dict(n=len(rows),counts={k:sum(bool(r[f]) for r in rows)
                                    for k,f in (("valid","validAction"),("supported","supported"),("assertedError","error"))},
                means=result,medianSeconds=statistics.median(r["seconds"] for r in rows),
                actions=dict(Counter(r["action"] or "malformed" for r in rows)))


def bootstrap(obs):
    grouped=defaultdict(lambda:defaultdict(list))
    for panel,scenario,values in obs:
        grouped[panel][str(scenario)].append(values)
    rng=np.random.default_rng(415372)
    numerator=np.zeros((10000,len(NAMES)))
    denominator=np.zeros(10000)
    for p,loci in sorted(grouped.items()):
        groups=[loci[k] for k in sorted(loci)]
        nums=np.array([np.sum(g,axis=0) for g in groups])
        ns=np.array(list(map(len,groups)))
        draw=rng.integers(len(groups),size=(len(denominator),len(groups)))
        numerator+=nums[draw].sum(axis=1)
        denominator+=ns[draw].sum(axis=1)
    draws=numerator/denominator[:,None]
    point=np.mean([v for _,_,v in obs],axis=0)
    lo,hi=np.quantile(draws,[.025,.975],axis=0)
    return {k:dict(difference=float(point[i]),interval95=[float(lo[i]),float(hi[i])])
            for i,k in enumerate(NAMES)}


def compare(pairs):
    old=[a for a,b in pairs]; new=[b for a,b in pairs]
    gained=[dict(panel=a["panel"],id=a["id"],tier=a["tier"],arm=b["arm"])
            for a,b in pairs if b["supported"] and not a["supported"]]
    lost=[dict(panel=a["panel"],id=a["id"],tier=a["tier"],arm=a["arm"])
          for a,b in pairs if a["supported"] and not b["supported"]]
    return dict(first=summary(old),second=summary(new),paired=bootstrap(
                [(a["panel"],a["scenario"],metrics(b)-metrics(a)) for a,b in pairs]),
                secondOnly=gained,firstOnly=lost,bothSupported=sum(a["supported"] and b["supported"] for a,b in pairs),
                neither=sum(not a["supported"] and not b["supported"] for a,b in pairs))


def original_view(root,key,locks):
    panel,qid,tier,menu=key
    name=wire([panel,qid,menu])
    path=root/tier/(sha(name)+".json.gz")
    assert study.filehash(path)==locks[tier]["cases"][name]
    record=json.loads(gzip.decompress(path.read_bytes()))
    assert [record["panel"],record["id"],record["size"],record["arm"]]==list(key)
    text=record["visibleText"]
    assert sha(text)==record["visibleSHA256"]
    menu_block="\n\nAvailable reads\n"+wire(record["offered"])
    at=text.index(menu_block)
    end=at+len(menu_block)
    assert not text[end:] or text[end:].startswith("\n\n")
    initial=text[:end]
    n=tokens(initial)
    assert n==record["plannerViewTokens"]
    return initial.encode("utf-8"),n


def run(stage):
    base=study.RECORDS/"workspace-chooser"/stage
    dest=study.RECORDS/"workspace-chooser-bound"/stage
    def read(root):
        rows=study.read(root/"evaluator/scored.json")
        keyed={(r["panel"],r["id"],r["tier"],r["arm"]):r for r in rows}
        assert len(keyed)==len(rows)
        return keyed
    ordinary=read(base); bound=read(dest)
    assert set(ordinary)==set(bound), "Both encodings must cover the same complete model, menu, question grid."
    assert {k[-1] for k in ordinary}=={"read","source"}
    assert all(ordinary[k]["scenario"]==bound[k]["scenario"] and
               ordinary[k]["canCompute"]==bound[k]["canCompute"] for k in ordinary)
    tiers={k[2] for k in ordinary}
    seals={r:{t:study.read(r/(t+"-complete.json")) for t in tiers} for r in (base,dest)}
    identical=[]
    for k in sorted(ordinary):
        orig,n=original_view(base,k,seals[base])
        candidate,m=original_view(dest,k,seals[dest])
        assert orig==candidate and n==m, ("Changed observed planner evidence or offered operation",k)
        identical.append(dict(panel=k[0],id=k[1],tier=k[2],menu=k[3],initialSHA=sha(orig.decode("utf-8")),
                              bytes=len(orig),plannerViewTokens=n))
    study.write_once(dest/"matching-initial-views.json",identical)
    qkeys=sorted({k[:3] for k in ordinary})
    groups={"all":qkeys}
    for field,pos in (("panel",0),("tier",2)):
        groups.update({field+"/"+str(v):[k for k in qkeys if k[pos]==v] for v in sorted({k[pos] for k in qkeys})})
    outcomes={}
    for label,keys in groups.items():
        within={}
        for method,records in (("original",ordinary),("bound",bound)):
            within[method]=compare([(records[k+("read",)],records[k+("source",)]) for k in keys])
        between={menu:compare([(ordinary[k+(menu,)],bound[k+(menu,)]) for k in keys])
                 for menu in ("read","source")}
        interaction=[]
        for k in keys:
            a,b=ordinary[k+("read",)],ordinary[k+("source",)]
            c,d=bound[k+("read",)],bound[k+("source",)]
            interaction.append((a["panel"],a["scenario"],(metrics(d)-metrics(c))-(metrics(b)-metrics(a))))
        outcomes[label]=dict(originalVsBound=between,readVsSource=within,interaction=bootstrap(interaction))
    study.write_once(dest/"paired-effect.json",dict(records={
        label:study.filehash(path/"evaluator/scored.json") for label,path in (("original",base),("bound",dest))},
        clusters="Resampled whole original source scenarios within each persona, retaining shared questions, menus and both model tiers. Ten thousand replicates, seed 415372.",
        equalObservedPlannerViews=len(identical),matchingInitialViews=study.filehash(dest/"matching-initial-views.json"),groups=outcomes))
    lines=["# Restricting the model to available actions","",
           "Every cell uses the same original questions and models. ‘Gained’ and ‘lost’ count individual answers that changed full-support status when the decoder restricted the available choices.","",
           "| Group | Menu | Valid original → bound | Supported original → bound | Gained | Lost | Total tokens original → bound¹ | Seconds original → bound¹ |",
           "|---|---|---:|---:|---:|---:|---:|---:|"]
    for label,metrics_by in outcomes.items():
        for arm,cell in metrics_by["originalVsBound"].items():
            a,b=cell["first"],cell["second"]
            lines.append(f"| {label} | {arm} | {a['counts']['valid']} → {b['counts']['valid']} / {a['n']} | "
                         f"{a['counts']['supported']} → {b['counts']['supported']} / {a['n']} | "
                         f"{len(cell['secondOnly'])} | {len(cell['firstOnly'])} | "
                         f"{a['means']['totalTokens']:.0f} → {b['means']['totalTokens']:.0f} | "
                         f"{a['means']['seconds']:.1f} → {b['means']['seconds']:.1f} |")
    lines+=["","¹ Arithmetic means across native trajectories, including action selection. The JSON includes medians, paired source-scenario intervals, effects within each menu, changes in the difference between menus, and every switched question. This diagnostic was proposed after invalid actions appeared in the historical pilot.",
            "","[Paired effects and individual gains and losses](paired-effect.json)",""]
    (dest/"paired-effect.md").write_text("\n".join(lines))
    return outcomes


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage",choices=["pilot","strict"]);run(p.parse_args().stage)
