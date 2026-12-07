"""Recognize consecutive right-aligned numeric cells and their printed original context."""
import re
from dataclasses import dataclass

FIELD=re.compile(r"\S+(?: \S+)*")
NUM=re.compile(r"^\(?\s*[$£€]?\s*(?:[−+\-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)|[—–-])\s*%?\s*\)?(?:\*|†)?$")
YEAR=re.compile(r"\b(?:19|20)\d{2}\b")
UNIT=re.compile(r"\b(?:in|in units of|expressed in)\s+(?:U\.?S\.?\s+)?(?:dollars?\s+in\s+)?(?:millions?|billions?|thousands?|percentages?)\b",re.I)
TITLE=re.compile(r"\b(?:balance sheets?|statements? of (?:income|operations|cash flows|earnings|financial position)|results of operations)\b",re.I)


@dataclass
class Line:
    n: int
    lo: int
    hi: int
    text: str
    fields: list


def lines(raw):
    start=0;result=[]
    for n,part in enumerate(raw.splitlines(keepends=True)):
        body=part.rstrip("\r\n")
        fs=list(FIELD.finditer(body))
        result.append(Line(n,start,start+len(body),body,fs))
        start+=len(part)
    return result


def candidate(line):
    fs=line.fields
    if len(fs)<2 or not re.search(r"[A-Za-z]{2}",fs[0][0]) or len(fs[0][0])>145:return None
    if fs[0].start()>72:return None
    values=[f for f in fs[1:] if NUM.fullmatch(f[0])]
    if not values or not any(re.search(r"\d",v[0]) for v in values):return None
    if all(YEAR.fullmatch(v[0]) for v in values):return None
    return tuple(v.end() for v in values)


def aligned(a,b):
    return any(abs(i-j)<=5 for i in a for j in b)


def context(all_lines,start,edges):
    header=unit=title=None
    sample=all_lines[max(0,start-14):start]
    for line in reversed(sample):
        if not line.fields:continue
        s=line.text
        if unit is None and UNIT.search(s):unit=line
        if title is None and len(s.strip())<=185 and TITLE.search(s):title=line
        if header is not None:continue
        years=list(YEAR.finditer(s))
        if len(years)>=2 and sum(any(abs(y.end()-j)<=15 for j in edges) for y in years)>=2:
            header=line
        elif len(line.fields)>=2 and len(s.strip())<205 and not UNIT.search(s):
            labels=[f for f in line.fields if re.search(r"[a-zA-Z]",f[0]) and not re.search(r"\d",f[0])]
            # Require two independent horizontal alignments; long standalone prose is never a header.
            if len(labels)>=2 and sum(any(abs(f.end()-j)<=12 for j in edges) for f in labels)>=2:header=line
    result={}
    for k,line in (("header",header),("unit",unit),("title",title)):
        if line:result[k]=[line.n,line.lo,line.hi]
    return result


def parse(raw):
    ls=lines(raw)
    candidates={l.n:cols for l in ls if (cols:=candidate(l))}
    runs=[];run=[]
    for n,edges in candidates.items():
        if run and (n-run[-1]>4 or not aligned(candidates[run[-1]],edges)):
            runs.append(run);run=[]
        run.append(n)
    if run:runs.append(run)
    result=[]
    for run in runs:
        if len(run)<2:continue
        if len(run)==2 and max(len(candidates[n]) for n in run)<2:continue
        for n in run:
            l=ls[n];ctx=context(ls,run[0],candidates[n])
            result.append(dict(line=n,start=l.lo,end=l.hi,label=l.fields[0][0],valueEnds=list(candidates[n]),context=ctx))
    return result
