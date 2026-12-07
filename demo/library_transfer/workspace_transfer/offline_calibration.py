"""Select masked original-citation reviews without opening model judgments."""
import argparse

from demo.library_transfer.eval import study
from . import offline
from .offline_grades import JUDGE
from .offline_study import ARMS,sha


def form(stage):
    folder=offline.OUT/stage/"evaluator"
    records=study.read(folder/"all-cards.json")
    cases=study.read(folder/"all-logical.json")
    personas=sorted({r["panel"] for r in cases})
    chosen=set()
    usedq=set()
    deck=[]
    k={}
    for p in personas:
        for tier in offline.MODELS:
            for turn in range(2):
                arm=ARMS[turn] if stage=="pilot" else ARMS[(turn+int(tier=="large"))%3]
                opts=[r for r in cases if r["panel"]==p and r["tier"]==tier and r["arm"]==arm and
                      r["id"] not in usedq and r["card"] not in chosen]
                r=min(opts,key=lambda x:sha("workspace-independent-calibration",stage,p,tier,arm,x["id"]))
                tag=sha("masked-offline-calibration",r["card"])[:15]
                chosen.add(r["card"])
                usedq.add(r["id"])
                deck.append({"id":tag,**records[r["card"]]})
                k[tag]=r["card"]
    deck.sort(key=lambda d:d["id"])
    study.write_once(folder/"calibration/blind.json",dict(rubric=JUDGE,cards=deck))
    study.write_once(folder/"calibration/key.json",k)
    print(stage,len(deck),"calibration cards")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage");form(p.parse_args().stage)
