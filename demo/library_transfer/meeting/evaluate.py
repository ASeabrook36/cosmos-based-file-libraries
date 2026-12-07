"""Compare sealed QMSum evidence with the original annotations, at the whole-meeting cluster level."""
import argparse
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean,median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.meeting.reader import ARMS, WHOLE
from demo.library_transfer.meeting.run import neutral
from demo.library_transfer.reader.engine import tokens


def bigrams(text):
    words=re.findall(r"[^\W_]+",text.casefold())
    return set(zip(words,words[1:]))


def evidence_ranges(spans, turns, selected):
    ranges = sorted(set((int(a),int(b)) for a,b in spans))
    assert all(0<=a<=b<len(turns) for a,b in ranges)
    coverage=[]
    for a,b in ranges:
        available=sum(tokens(t["content"]) for t in turns[a:b+1])
        shown=sum(v for k,v in selected.items() if a<=k<=b)
        if available:
            coverage.append(shown >= min(40, available))
    fraction=sum(v for k,v in selected.items() if any(a<=k<=b for a,b in ranges))/max(1,sum(selected.values()))
    return dict(fractionIntervals=mean(coverage), allIntervals=int(all(coverage)), relevantSourceFraction=fraction) if coverage else {}


def score(data,root):
    lock=study.read(root/"lock.json")
    for n,h in lock["methods"].items():
        assert study.filehash(Path(__file__).with_name(n))==h
    results=[]
    for spec in lock["files"]:
        path=spec["path"]
        domain=path.split("/")[1]
        dest=root/domain/(Path(path).stem+".json")
        if not dest.is_file():
            continue
        frozen=study.read(dest)
        original=data/path
        assert frozen["documentSHA256"]==study.filehash(original)==spec["sha256"]
        source=study.read(original)
        turns=source["meeting_transcripts"]
        qids=list(neutral(source,path))
        general=source["general_query_list"]
        specific=source["specific_query_list"]
        for n,((k,q),labeled,row) in enumerate(zip(qids,general+specific,frozen["rows"],strict=True)):
            assert k==row["id"] and q==row["question"]
            if "excluded" in row:
                continue
            kind="specific" if n>=len(general) else "overview" if WHOLE.search(q) else "otherGeneral"
            intervals=labeled.get("relevant_text_span",[])
            topics=[r["relevant_text_span"] for r in source["topic_list"] if r["relevant_text_span"]]
            target=bigrams(labeled["answer"])
            arms={}
            for arm,p in row["arms"].items():
                pieces=p["source"]
                assert len({tuple(r) for r in pieces})==len(pieces) and 0<p["tokens"]<=900
                shown=defaultdict(int)
                grams=set()
                ranges=defaultdict(list)
                for t,a,b in pieces:
                    assert 0<=a<b<=len(turns[t]["content"])
                    assert all(b<=left or a>=right for left,right in ranges[t])
                    ranges[t].append((a,b))
                    text=turns[t]["content"][a:b]
                    shown[t]+=tokens(text)
                    grams.update(bigrams(text))
                vals={"tokens":p["tokens"], "retrievalMs":p["retrievalMs"],
                      "referenceBigramRecall":len(grams & target)/max(1,len(target))}
                if intervals:
                    vals.update(evidence_ranges(intervals,turns,shown))
                if kind=="overview" and topics:
                    bytopic=[evidence_ranges(s,turns,shown) for s in topics]
                    vals["topicCoverage"]=mean(v["fractionIntervals"] > 0 for v in bytopic if v)
                arms[arm]=vals
            results.append(dict(id=k,domain=domain,meeting=path,kind=kind,annotatedIntervals=len(intervals),arms=arms))
    assert len({r["meeting"] for r in results})==len(lock["files"])
    tables={}
    for kind in ("specific","overview","otherGeneral"):
        for domain in ("all","Academic","Product","Committee"):
            group=[r for r in results if r["kind"]==kind and domain in ("all",r["domain"])]
            if not group:
                continue
            stats={}
            measures=set().union(*(r["arms"]["flat"].keys() for r in group))
            for arm in ARMS:
                stats[arm]={m:(median if m=="retrievalMs" else mean)(r["arms"][arm][m] for r in group if m in r["arms"][arm]) for m in measures}
            pairs={}
            for label in sorted(measures & {"fractionIntervals","topicCoverage","relevantSourceFraction"}):
                for base in ("flat","nearby","wideNearby","diverse","regularParents"):
                    grouped=defaultdict(lambda:defaultdict(list))
                    for r in group:
                        if label in r["arms"][base]:
                            grouped[r["domain"]][r["meeting"]].append(r["arms"]["topicParents"][label]-r["arms"][base][label])
                    if not grouped:continue
                    rng=np.random.default_rng(139744)
                    total=np.zeros(4000); denom=np.zeros(4000)
                    for meetings in grouped.values():
                        vals=np.array([sum(v) for v in meetings.values()]); sizes=np.array([len(v) for v in meetings.values()])
                        draw=rng.integers(len(vals),size=(4000,len(vals)))
                        total+=vals[draw].sum(1);denom+=sizes[draw].sum(1)
                    pairs[f"{label} vs {base}"]=(100*np.quantile(total/denom,[.025,.975])).tolist()
            tables[kind+"/"+domain]=dict(questions=len(group),meetings=len({r["meeting"] for r in group}),byArm=stats,pairedIntervalsPP=pairs)
    return dict(questions=len(results),tables=tables,rows=results)

if __name__=="__main__":
    c=argparse.ArgumentParser(description=__doc__)
    c.add_argument("--data",type=Path,required=True)
    c.add_argument("--records",type=Path,required=True)
    a=c.parse_args()
    result=score(a.data,a.records)
    study.write_once(a.records/"outcomes.json",result)
    for group in ("specific/all","overview/all"):
        print(group,result["tables"][group],flush=True)
