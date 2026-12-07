"""Source-original and answer-literal audit of every completed historical guarded-operation answer."""
import gzip
import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from demo.library_transfer.eval import study
from . import offline, offline_grades, typed_eval
from .offline_study import ARMS

# Manual independent readings of what each final answer actually asserted, ordered
# flat-small, flat-large, near-small, near-large, operation-small, operation-large.
# No number is inferred from a file/task identifier, cited excerpt or the evaluator reference.
READINGS={
    "ws_lite_386_ext_0185":[None,None,None,None,None,6],
    "ws_lite_386_ext_0190":[847,847,847,847,10,None],
    "ws_lite_44_aq002":[["Feature 13"],["Feature 4"],None,None,["Feature 4"],["Feature 4"]],
    "ws_lite_44_ext_0195":[10,1,105,None,None,50],
    "ws_lite_44_ext_0196":[15,6,8,9,None,None],
    "ws_lite_44_ext_0197":[10,6,1,None,None,50],
    "pool_t_0027":[10,None,None,4,14,None],
}
COUNTS={0:"zero",1:"one",2:"two",3:"three",4:"four",5:"five",6:"six",7:"seven",8:"eight",9:"nine",10:"ten",14:"fourteen"}


def analyze():
    base=offline.OUT/"activated"
    sealed=gzip.decompress((base/"all-inputs.json.gz").read_bytes())
    views=json.loads(sealed)
    scored={(r["id"],r["tier"],r["arm"]):r for r in study.read(base/"evaluator/all-scored.json")}
    keys=offline_grades.load_keys("activated", {p:[r["id"] for r in rs] for p,rs in study.read(base/"sample.json")["panels"].items()})
    source={}
    for r in views:
        if r["arm"]!="agent":continue
        sid=r["id"]; s=r["sources"][0]; p=s["proof"]
        file=typed_eval.reserve.CACHE/"input"/r["panel"]/s["path"]
        assert study.filehash(file)==s["revision"]==p["revision"]
        wb=load_workbook(file,read_only=True,data_only=True)
        grid=list(wb[p["sheet"]].values)
        wb.close()
        if sid=="ws_lite_44_aq002":
            header=next(i for i,row in enumerate(grid) if "Number of Functional Requirements" in row)
            features=grid[header].index("Feature"); numbers=grid[header].index("Number of Functional Requirements")
            cells=[(j,row[features],row[numbers]) for j,row in enumerate(grid[header+1:],header+2)
                   if row[features] is not None and isinstance(row[numbers],(int,float))]
            peak=max(v[2] for v in cells)
            target=[v[1] for v in cells if v[2]==peak]
            addr=[dict(row=j,label=c,numericValue=v) for j,c,v in cells if v==peak]
            note="All features tied for the largest numeric count are materially relevant. Giving one member is a partial answer."
        else:
            expected=("Product" if sid=="pool_t_0027" else
                      "Response ID" if sid=="ws_lite_386_ext_0190" else
                      "Funnel Step" if sid=="ws_lite_386_ext_0185" else "Task ID")
            header=next(i for i,row in enumerate(grid) if expected in row)
            col=grid[header].index(expected)
            addr=[dict(row=j,column=col+1) for j,row in enumerate(grid[header+1:],header+2) if row[col] is not None and str(row[col]).strip()]
            target=len(addr)
            note=("The exact quoted field 'Product List' is the sheet/preamble title; the governing field name is 'Product'. "
                  "Fourteen is supported for the ordinary product-entry interpretation. The literal-field reading is unresolved."
                  if sid=="pool_t_0027" else "Count the populated data records below the original governing header.")
        view=json.loads(r["text"].split("\n\n")[0].split("\n",1)[1])
        assert target==view["result"]
        manifest={x["source_id"]:x for x in study.read(study.RECORDS/"worksurface-input"/(r["panel"]+".json"))["files"]}
        replay=typed_eval.check(r["panel"],dict(proof=p,sourceIds=[s["document"]],answer=target),manifest)
        assert replay["status"]=="verified",replay
        source[sid]=dict(question=r["question"],sourcePath=s["path"],revision=s["revision"],sheet=p["sheet"],
                         headerLine=header+1,coordinates=addr,originalAnswer=target,officialAnswer=keys[sid]["referenceAnswer"],
                         note=note,receiptSHA=view["receipt"],nativeReplay=replay)
    assert set(source)==set(READINGS)
    detail=[]
    for r in views:
        sid=r["id"]; arm=r["arm"]; src=source[sid]
        for it,tier in enumerate(offline.MODELS):
            file=base/"answers"/tier/(r["key"]+".json")
            answer=study.read(file)["answer"] or {}; text=answer.get("answer",""); declared=answer.get("status")=="answered"
            reading=READINGS[sid][2*ARMS.index(arm)+it]
            if reading is not None:
                needles=reading if isinstance(reading,list) else [str(reading)]
                assert all(re.search(r"(?<!\w)"+re.escape(str(x))+r"(?!\w)",text,re.I) or
                           (str(x).isdigit() and re.search(r"\b"+COUNTS.get(int(x),"@@")+r"\b",text,re.I)) for x in needles), (sid,tier,arm,text)
            published=src["officialAnswer"]
            if isinstance(published,str) and published.isdigit():published=int(published)
            official=reading==published or (isinstance(reading,list) and reading==[published])
            correct=reading==src["originalAnswer"]
            cites=answer.get("citations") or []
            verified="V1" in cites and arm=="agent" and bool(r["sources"]) and src["nativeReplay"]["status"]=="verified"
            incorrect_location="github.com/" in text and "github.com/" not in r["text"]
            alias=sid=="pool_t_0027"
            partial_tie=isinstance(reading,list) and bool(set(reading)&set(src["originalAnswer"])) and not correct
            threshold=declared and correct and verified
            rigorous=threshold and not alias and not incorrect_location
            # For these actual responses no ordinary answer supplies a complete source-native result.
            # We did not use the verified-operation handle as a requirement for ordinary support.
            assert arm=="agent" or not correct
            original=scored[sid,tier,arm]
            detail.append(dict(id=sid,panel=r["panel"],tier=tier,arm=arm,answerSHA=study.filehash(file),
                originalText=text,status=answer.get("status"),citations=cites,assertedValue=reading,
                verifiedResultActuallyStated=bool(declared and correct),publishedValueActuallyStated=bool(declared and official),
                independentlyCitedOperation=verified,completeSourceSupport=bool(rigorous),scopeSensitive=bool(threshold and alias),
                fabricatedLocation=incorrect_location,partialTie=partial_tie,
                previousJudgeFull=original["supported"],previousJudgeOfficial=original["official"]))
    sums={}
    for tier in ["all",*offline.MODELS]:
        for arm in ARMS:
            subset=[r for r in detail if r["arm"]==arm and tier in ("all",r["tier"])]
            sums[tier+"/"+arm]=dict(n=len(subset),**{k:sum(bool(r[k]) for r in subset) for k in (
                "verifiedResultActuallyStated","publishedValueActuallyStated","independentlyCitedOperation",
                "completeSourceSupport","scopeSensitive","fabricatedLocation","partialTie","previousJudgeFull","previousJudgeOfficial")})
    study.write_once(base/"original-answer-audit.json",dict(sources=source,answers=detail,summary=sums,
            auditProgram=study.filehash(Path(__file__)),originalBlindGrades=study.filehash(base/"evaluator/all-scored.json")))
    print(json.dumps({k:v for k,v in sums.items() if k.startswith("all/")},indent=2))


if __name__=="__main__":analyze()
