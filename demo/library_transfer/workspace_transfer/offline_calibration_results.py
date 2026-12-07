"""Compare masked source audit decisions with the local evaluator on reserved, distinct cases."""
import argparse,collections
from demo.library_transfer.eval import study
from . import offline
from .offline_grades import FIELDS


def compare(stage):
    pre=offline.OUT/stage/"evaluator"
    dest=pre/"calibration"
    key=study.read(dest/"key.json")
    independent=study.read(dest/"review.json")
    assert set(key)=={r["id"] for r in independent}
    detail=[]
    counts=collections.Counter()
    primary=collections.Counter()
    for r in independent:
        got=study.read(pre/"judgments"/(key[r["id"]]+".json"))["answer"] or {}
        row={"id":r["id"],"independent":r,"model":got}
        for name,opts in FIELDS.items():
            assert r[name] in opts
            counts[name]+=int(got.get(name)==r[name])
        primary[str(r["sourceAnswer"]=="full")+"/"+str(got.get("sourceAnswer")=="full")]+=1
        detail.append(row)
    output=dict(n=len(detail),exactCategoryAgreements=counts,sourceFullIndependentThenModel=primary,
                reviewSHA=study.filehash(dest/"review.json"),modelsAndIndependent=detail)
    study.write_once(dest/"agreement.json",output)
    print(stage,len(detail),dict(counts),dict(primary))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage");compare(p.parse_args().stage)
