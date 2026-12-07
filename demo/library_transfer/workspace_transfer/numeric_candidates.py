"""Locked answer-only numeric check on the fresh static trial, with independent native operation replay."""
import argparse
import gzip
import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import sleep

from demo.library_transfer.eval import study
from . import offline, offline_grades, typed_eval
from .offline_study import ARMS, read_lines

UNIT=re.compile(r"^\s*([$£€]?)\s*([+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))\s*(%?)\s*$")
NUM=re.compile(r"(?<![\w./])([$£€]?)\s*([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(\s*%?)(?![\w/])")
WORDS=("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
       "seventeen eighteen nineteen twenty").split()
WORD=dict(zip(WORDS,range(21))) | dict(thirty=30,forty=40,fifty=50,sixty=60,seventy=70,eighty=80,ninety=90)
WORD_PATTERN=re.compile(r"\b(?:(?:minus|negative)\s+)?(?:"+"|".join(WORD)+r")(?:(?:[ -]+)(?:"+
                        "|".join([*WORD,"hundred","thousand","million","billion"])+r")\b|\s+and\s+(?=(?:"+
                        "|".join(WORD)+r")\b))*",re.I)
IGNORE=re.compile(r"(?:https?://|www\.)\S+|\b\S+\.(?:xlsx?|csv|tsv|docx?|pdf|pptx?|md|json|txt)\b|"
                  r"\b(?:task|scenario|file|sheet|row|column|cell|source)\s*(?:#|id\b)?\s*[_:-]?\s*\d+\b|"
                  r"\[[SV]\d+\]|\b\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?\b|\b[A-Z]{1,3}\d+\b",re.I)


def scalar(x):
    if isinstance(x,bool) or not isinstance(x,(str,int,float)):return None
    m=UNIT.fullmatch(str(x))
    if not m:return None
    try: d=Decimal(m[2].replace(",","").replace("−","-"))
    except InvalidOperation:return None
    return (d,m[1]+m[3]) if d.is_finite() else None


def word_number(s):
    words=re.findall(r"[a-z]+",s.casefold())
    sign=-1 if words[0] in ("minus","negative") else 1
    small=total=0
    for x in words:
        if x in WORD:small+=WORD[x]
        elif x=="hundred":small=max(1,small)*100
        elif x in ("thousand","million","billion"):
            total+=max(1,small)*{"thousand":1000,"million":10**6,"billion":10**9}[x];small=0
    return Decimal(sign*(total+small))


def candidates(answer):
    clean=IGNORE.sub(" ",answer)
    vals=set()
    for m in NUM.finditer(clean):
        v=scalar("".join(m.groups()).strip())
        if v:vals.add(v)
    for m in WORD_PATTERN.finditer(clean):
        if m.end()<len(clean) and clean[m.end()].isalpha():continue
        tail=clean[m.end():].lstrip().casefold()
        vals.add((word_number(m[0]),"%" if tail.startswith(("%","percent")) else ""))
    return vals


def check(target,values):
    if target is None:return None
    v,u=target
    matches={x for x in values if x[0]==v and (not u or x[1]==u)}
    return "sole" if matches and values==matches else "among_multiple" if matches else "absent"


def pack(x):
    return None if x is None else [str(x[0]),x[1]]


def run(wait):
    stage="strict"
    dest=offline.OUT/stage
    pre=dest/"evaluator"
    output=pre/"numeric-candidates"
    output.mkdir(parents=True,exist_ok=True)
    study.write_once(output/"protocol.json",dict(code=study.filehash(Path(__file__)),
        predeclared="Apply to all 90 original reserved questions and both readers for every arm. Keep initial judges. A numeric gate records whether a scalar evidenced by independently replayed source operation or publisher appears in the actual candidate answer. Report sole, among several, absent, unscorable, and unsupported source intent separately. Raw counts are not an answer accuracy estimator.",
        scope="Scalar decimal, currency or percent. Compare values without conversion or rounding. Ignore printed filenames, handles, date labels and task/row identifiers; recognize simple English counts. Missing targets are retained as unscorable. Some literal values can be incidental. A matched literal is necessary for this diagnostic and does not establish a correct interpretation or original-source support."))
    final=pre/"all-scored.json"
    while not final.exists():
        if not wait:return
        sleep(30)
    sample=study.read(dest/"sample.json")
    ids={p:{q["id"] for q in qs} for p,qs in sample["panels"].items()}
    keys=offline_grades.load_keys(stage,ids)
    proposals={}
    for p,selected in ids.items():
        meta=study.read(study.RECORDS/"worksurface-transfer-input"/(p+".json"))["files"]
        manifest={f["source_id"]:f for f in meta}
        for r in read_lines(study.RECORDS/"workspace-transfer"/p/"packets.jsonl.gz"):
            if r["id"] not in selected:continue
            prop=r.get("proposal"); target=None; receipt=None
            if prop and scalar(prop.get("answer")) is not None:
                receipt=typed_eval.check(p,prop,manifest)
                if receipt["status"]=="verified":target=scalar(prop["answer"])
            proposals[r["id"]]=(target,receipt)
    rows=[]
    for r in study.read(final):
        actual=study.read(dest/"answers"/r["tier"]/(r["opening"]+".json"))
        text=(actual.get("answer") or {}).get("answer","")
        vals=candidates(text)
        pub=scalar(keys[r["id"]]["referenceAnswer"])
        native,receipt=proposals[r["id"]]
        rows.append(dict(id=r["id"],panel=r["panel"],tier=r["tier"],arm=r["arm"],card=r["card"],
                    answer=text,asserted=r["answered"],judgeFull=r["supported"],judgeOfficial=r["official"],
                    verifiedNative=pack(native),official=pack(pub),candidateValues=[pack(v) for v in sorted(vals)],
                    officialMention=check(pub,vals),sourceMention=check(native,vals),sourceReplay=receipt,
                    printCitations=r["cited"],allMappedFilesCited=r["allIDsCited"]))
    totals={}
    for group in ["all",*offline.MODELS]:
        for arm in ARMS:
            sub=[r for r in rows if r["arm"]==arm and group in ("all",r["tier"])]
            m={}
            for kind in ["officialMention","sourceMention"]:
                eligible=[r for r in sub if r[kind] is not None]
                m[kind]=dict(eligible=len(eligible),notEligible=len(sub)-len(eligible),
                    soleAsserted=sum(r[kind]=="sole" and r["asserted"] for r in eligible),
                    amongMultiple=sum(r[kind]=="among_multiple" for r in eligible),
                    absent=sum(r[kind]=="absent" for r in eligible),
                    judgeFullWhileAbsent=sum(r["judgeFull"] and r[kind]=="absent" for r in eligible),
                    judgeOfficialWhileAbsent=sum(r["judgeOfficial"] and r[kind]=="absent" for r in eligible))
            totals[group+"/"+arm]=dict(n=len(sub),checks=m)
    study.write_once(output/"results.json",dict(protocol=study.filehash(output/"protocol.json"),
                    sourceJudgments=study.filehash(final),rows=rows,summary=totals))
    print("Completed source- and candidate-literal checks",len(rows),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--wait",action="store_true");run(p.parse_args().wait)
