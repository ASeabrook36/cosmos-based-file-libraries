"""Check when exact annotated-quote coverage misses a sufficient source packet."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.sufficiency.audit import select

PANELS={"primary":"Primary","unscoped":"Authored-unscoped","external-b-scoped":"Published-B","external-c-scoped":"Published-C"}


def compare():
    folder=study.RECORDS/"source-sufficiency"
    joint=study.read(folder/"joint.json")
    assert joint["sources"]["examiner-2.json"]==study.filehash(folder/"examiner-2.json")
    cases,links=select()
    assert links==study.read(folder/"design.json")["link"]
    decisions=study.read(folder/"examiner-2.json")
    aggregates=defaultdict(Counter)
    notes=[]
    for stage,panel in PANELS.items():
        _,original=study.verify_seal(study.root_for(stage))
        source=ProofCoverage(panel)
        for item in links:
            if item["stage"]!=stage:continue
            i,arm,k=item["id"],item["arm"],item["case"]
            packet=original[i][arm]
            exact=source.score(i,packet)
            reviewed=all(f["eligibleProof"] for f in decisions[k])
            label="unmapped" if exact is None else "exact" if exact else "missing"
            label += "_examiner_found" if reviewed else "_examiner_missing"
            for group in ("all",stage,arm):aggregates[group][label]+=1
            notes.append(dict(stage=stage,id=i,arm=arm,exactCoverage=exact,examinerVerified=reviewed,case=k))
    assert len(notes)==144
    return dict(joint=study.filehash(folder/"joint.json"),groups=dict(aggregates),rows=notes)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    out=compare();study.write_once(a.out,out);print(out["groups"]["all"])
