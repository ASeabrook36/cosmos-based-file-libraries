"""Measure how source-only calibration choices transfer to authentic questions and independent evidence."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.meeting.reader import ARMS


def summarize(root):
    lock=study.read(root/"lock.json")
    assert lock["code"]["outcomes.py"]==study.filehash(Path(__file__))
    choices={}
    for p in root.glob("*/*.json"):
        row=study.read(p); choices[row["domain"],row["document"]]=row["selected"]
    assert len(choices)==166
    legal=study.read(study.RECORDS/"legal-scope/evidence.json")
    meetings=study.read(study.RECORDS/"meetings/outcomes.json")
    events=defaultdict(list)
    for row in legal["rows"]:
        scores={m:v["primary"]["recall"] for m,v in row["arms"].items() if v["primary"]}
        if scores:events[row["domain"]].append((row["document"],row["queryID"],scores))
    for row in meetings["rows"]:
        if row["kind"]=="specific" and "fractionIntervals" in row["arms"]["flat"]:
            events["meeting"].append((row["meeting"],row["id"],{m:r["fractionIntervals"] for m,r in row["arms"].items()}))
    result={}
    for domain,questions in events.items():
        records=defaultdict(list)
        for doc,k,v in questions:records[doc].append(v)
        oracle={doc:max(ARMS,key=lambda a:sum(s[a] for s in rs)) for doc,rs in records.items()}
        arms=(*ARMS,"calibrated","hindsight")
        per=defaultdict(list)
        for doc,k,scores in questions:
            selection=choices[domain,doc]
            per[doc].append({**scores,"calibrated":scores[selection],"hindsight":scores[oracle[doc]]})
        values={a:mean(v[a] for sub in per.values() for v in sub) for a in arms}
        ci={}
        for base in ARMS:
            sums=np.array([sum(v["calibrated"]-v[base] for v in sub) for sub in per.values()])
            sizes=np.array([len(sub) for sub in per.values()])
            rng=np.random.default_rng(24179);draw=rng.integers(len(sizes),size=(10000,len(sizes)))
            ci[base]=(100*np.quantile(sums[draw].sum(1)/sizes[draw].sum(1),[.025,.975])).tolist()
        result[domain]=dict(questions=len(questions),documents=len(per),scores=values,pairedCIpp=ci,
                             selections=dict(Counter(s for (dom,doc),s in choices.items() if dom==domain)))
    return dict(procedure=study.filehash(root/"lock.json"),queryGenerationSeconds=study.read(root/"queries.json")["seconds"],scores=result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();result=summarize(a.out);study.write_once(a.out/"outcomes.json",result)
    print(result["scores"],flush=True)
