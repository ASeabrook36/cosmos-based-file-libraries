"""Join independent validity of the cited evidence to the reference-aware grade on disputed published answers."""

from collections import Counter

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import disputed_cards as form,native


def run():
    stage=native.stage("Software")
    ballot=study.read(form.OUT/"key.json")
    audits=study.read(stage/"published-key-audit.json")
    grades={(r["id"],r["tier"],r["arm"]):r for r in study.read(stage/"reviews.json")["rows"]}
    decisions={k:[] for k in ballot}
    shas={}
    for which in [1,2]:
        path=form.OUT/f"review-{which}.json"
        original=form.OUT/f"blind-{which}.json"
        votes=study.read(path)
        assert {v["id"] for v in votes}=={q["id"] for q in study.read(original)["cases"]}
        shas[path.name]=study.filehash(path)
        for v in votes:
            assert v["decision"] in {"fully_grounded","partial","unsupported"}
            decisions[v["id"]].append(v)
    rows=[]
    for k,arms in ballot.items():
        assert decisions[k]
        for a in arms:
            g=grades[a["id"],a["tier"],a["arm"]]
            valid=[v["decision"] for v in decisions[k]]
            rows.append(dict(**a,anonymousCard=k,verdict=audits[a["id"]],reviews=decisions[k],
                             unanimous=len(set(valid))==1, independentlyFullyGrounded=all(v=="fully_grounded" for v in valid),
                             releaseGradeCorrect=g["correct"],releaseFullySupported=g["supported"],releaseGradeReason=g["reason"]))
    summary={}
    for key in ["all","wrong","ambiguous","near","differences"]:
        r=[z for z in rows if key in ("all",z["arm"],z["verdict"])]
        summary[key]=dict(n=len(r),reviewersAgree=sum(v["unanimous"] for v in r),
                          independentlyFullyGrounded=sum(v["independentlyFullyGrounded"] for v in r),
                          referenceCorrect=sum(v["releaseGradeCorrect"] for v in r),
                          referenceFullySupported=sum(v["releaseFullySupported"] for v in r))
    study.write_once(form.OUT/"results.json",dict(summaries=summary,rows=rows,uniqueCards=len(ballot),
                    reviewerSHA256=shas,originalNativeReviewSHA256=study.filehash(stage/"reviews.json")))
    print("Independent two-case audit",summary,flush=True)


if __name__=="__main__":
    run()
