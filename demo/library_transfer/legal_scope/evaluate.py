"""Score independent expert evidence, preserving distinct questions, documents and alternative label policies."""
import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.legal_scope.sources import source
from demo.library_transfer.legal_scope.search import name
from demo.library_transfer.meeting.reader import ARMS


def merge(intervals,body):
    spans=[]
    for a,b in sorted(intervals):
        assert 0<=a<b<=len(body)
        if spans and (a<=spans[-1][1] or not body[spans[-1][1]:a].strip()):
            spans[-1][1]=max(b,spans[-1][1])
        else:
            spans.append([a,b])
    return spans


def judge(spans,key,txt):
    grades=[]
    for a,b in key:
        assert 0<=a<b<=len(txt)
        while a<b and txt[a].isspace():a+=1
        while b>a and txt[b-1].isspace():b-=1
        if b>a:grades.append(any(x<=a and y>=b for x,y in spans))
    return dict(recall=mean(grades),any=int(any(grades)),all=int(all(grades))) if grades else {}


def evaluate(data,root):
    here=Path(__file__).parent
    lock=study.read(root/"design.json")
    assert all(study.filehash(here/n)==h for n,h in lock["implementation"].items())
    summaries={}
    rows=[]
    for domain in ("privacy","contract"):
        for doc,lines,starts,questions,labels in source(data,domain,truth=True):
            p=root/domain/(name(doc)+".json.gz")
            result=json.loads(gzip.decompress(p.read_bytes()))
            assert set(result["rows"])==set(questions)==set(labels)
            assert result["sourceDigest"]==study.qc.digest(study.qc.encode(lines).encode())
            original=[" "]*(starts[-1]+len(lines[-1]))
            for start,line in zip(starts,lines,strict=True):original[start:start+len(line)]=line
            text="".join(original)
            for k,r in result["rows"].items():
                truth=labels[k]
                scored={}
                for arm,v in r.items():
                    spans=merge(v["spans"],text)
                    assert 0<v["tokens"]<=900
                    scored[arm]=dict(primary=judge(spans,truth["primary"],text),
                                     any=judge(spans,truth["any"],text),tokens=v["tokens"],ms=v["retrievalMs"])
                rows.append(dict(domain=domain,document=doc,queryID=k,category=truth["category"],
                                 marked=len(truth["primary"]),anyMarked=len(truth["any"]),arms=scored))
        domainrows=[r for r in rows if r["domain"]==domain]
        assert len(domainrows)==(400 if domain=="privacy" else 2091)
        for rule in ("primary","any"):
            usable=[r for r in domainrows if r["arms"]["flat"][rule]]
            stats={a:{**{k:mean(r["arms"][a][rule][k] for r in usable) for k in ("recall","any","all")},
                       "tokens":mean(r["arms"][a]["tokens"] for r in domainrows),
                       "medianMs":median(r["arms"][a]["ms"] for r in domainrows)} for a in ARMS}
            ci={}
            for base in ("flat","nearby","wideNearby","diverse","regularParents"):
                g=defaultdict(list)
                for r in usable:
                    g[r["document"]].append(r["arms"]["topicParents"][rule]["recall"]-r["arms"][base][rule]["recall"])
                sums=np.array([sum(v) for v in g.values()]);sizes=np.array([len(v) for v in g.values()])
                rng=np.random.default_rng(23163);draw=rng.integers(len(g),size=(10000,len(g)))
                ci[base]=(100*np.quantile(sums[draw].sum(1)/sizes[draw].sum(1),[.025,.975])).tolist()
            summaries[domain+"/"+rule]=dict(n=len(domainrows),positive=len(usable),noMarkedEvidence=len(domainrows)-len(usable),
                                             documents=len({r["document"] for r in domainrows}),byArm=stats,
                                             pairedDocument95PP=ci)
    return dict(sourceLock=study.filehash(root/"design.json"),summaries=summaries,rows=rows)

if __name__=="__main__":
    c=argparse.ArgumentParser(description=__doc__)
    c.add_argument("--data",type=Path,required=True);c.add_argument("--out",type=Path,required=True)
    a=c.parse_args();r=evaluate(a.data,a.out)
    study.write_once(a.out/"evidence.json",r)
    for k,s in r["summaries"].items():
        print(k,s["positive"],{a:round(v["recall"]*100,1) for a,v in s["byArm"].items()},flush=True)
