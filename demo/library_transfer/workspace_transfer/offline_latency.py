"""Join measured source search and actual local answer time by question and evidence view."""
import argparse,statistics
import numpy as np
from demo.library_transfer.eval import study
from . import offline
from .offline_study import ARMS,CAP,read_lines
from .offline_results import paired


def measure(stage):
    root=offline.OUT/stage
    pre=root/"evaluator"
    logical=study.read(pre/"all-scored.json")
    sample=study.read(root/"sample.json")
    sc={(p,r["id"]):r["scenario"] for p,rs in sample["panels"].items() for r in rs}
    timings={}
    for persona in sample["panels"]:
        source=study.RECORDS/"workspace-transfer"
        if stage in ("pilot","activated"):
            source=source/"development"
        targets={i for p,i in sc if p==persona}
        for raw in read_lines(source/persona/"packets.jsonl.gz"):
            if raw["id"] in targets:
                for arm in ARMS:
                    view=raw["arms"][f"{CAP}/{arm}"]
                    timings[persona,raw["id"],arm] = raw["queryMs"]+view["ms"]
    for r in logical:
        r["retrievalMS"]=timings[(r["panel"],r["id"],r["arm"])]
        r["retrievalAndAnswerSeconds"]=r["seconds"]+r["retrievalMS"]/1000
    keys=sorted({(r["panel"],r["tier"]) for r in logical})
    groups={}
    for p,t in [("any","any")]+keys:
        for arm in ARMS:
            rs=[r for r in logical if r["arm"]==arm and (p=="any" or (r["panel"],r["tier"])==(p,t))]
            if not rs: continue
            times=[r["retrievalAndAnswerSeconds"] for r in rs]
            groups[p+"/"+t+"/"+arm]=dict(n=len(rs),meanTotalSeconds=statistics.mean(times),medianTotalSeconds=statistics.median(times),
                                        p95TotalSeconds=float(np.quantile(times,.95)),
                                        meanAnswerSeconds=statistics.mean(r["seconds"] for r in rs),
                                        meanRetrievalMS=statistics.mean(r["retrievalMS"] for r in rs))
    for r in logical: r["seconds"]=r["retrievalAndAnswerSeconds"]
    paired_time=paired(logical)["metrics"]["seconds"]
    study.write_once(root/"all-latency.json",dict(method="Observed original query embedding + arm ranking/rendering + observed local answer. Additive estimate; same-prompt reuse explicitly retained.",byGroup=groups,pairedSeconds=paired_time))
    print(stage,groups["any/any/agent"],paired_time)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage");measure(p.parse_args().stage)
