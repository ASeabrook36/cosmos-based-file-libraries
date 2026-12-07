"""Map annotated expert source rows and actual numeric program arguments to original PDF bytes."""
from decimal import Decimal,InvalidOperation
import html
import re
from collections import defaultdict

NUM=re.compile(r"(?<![\w.])(?:\(?[−-]?(?:\$\s*)?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:[ \t]*%)?\)?)(?!\w)")
WORD=re.compile(r"[a-z0-9]+",re.I)
YR=re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def value(s):
    s=s.strip().replace("$","").replace(",","").replace(" ","").replace("−","-")
    if s.startswith("(") and s.endswith(")"):s="-"+s[1:-1]
    s=s.rstrip("%")
    try:return str(Decimal(s).normalize())
    except InvalidOperation:return None


def tokenized(s):
    return [m[0].lower() for m in WORD.finditer(html.unescape(re.sub("<[^>]*>","",s)))]


def amounts(s):
    return [(v,m.start(),m.end()) for m in NUM.finditer(s) if (v:=value(m[0])) is not None]


def arguments(program):
    required=set()
    for call in re.findall(r"[A-Za-z_]+\(([^()]*)\)",program):
        for a in call.split(","):
            v=value(a)
            if v is not None:required.add(v)
    return required


def term_span(ws,wanted):
    n=len(wanted)
    if not n:return None
    for i in range(len(ws)-n+1):
        if [t[0] for t in ws[i:i+n]]==wanted:return (ws[i][1],ws[i+n-1][2])
    return None


def lines(source):
    seq=[];a=0
    for raw in source.splitlines(keepends=True):
        text=raw.rstrip("\r\n");ws=[(m[0].lower(),a+m.start(),a+m.end()) for m in WORD.finditer(text)]
        seq.append((a,text,ws));a+=len(raw)
    return seq


def date_for(ls,n,x,year):
    for lo in range(n-1,max(-1,n-85),-1):
        a,text,_=ls[lo];dates=list(YR.finditer(text))
        if len(dates)<2:continue
        ds=sorted((abs(t.end()-x),t.start(),t.end(),t[0]) for t in dates)
        if ds[0][0]<=18 and ds[0][3]==year and ds[0][0]<ds[1][0]:
            return (a+ds[0][1],a+ds[0][2])
    return None


def table_entry(ls,grid,i):
    if not (0<=i<len(grid)) or not grid[i]:return []
    label=tokenized(str(grid[i][0]));out=[]
    if not label:return []
    for c,cell in enumerate(grid[i][1:],1):
        source_val=amounts(str(cell))
        if len(source_val)!=1:continue
        target=source_val[0][0]; header=str(grid[0][c]) if c<len(grid[0]) else ""
        dates=set(YR.findall(header));year=next(iter(dates)) if len(dates)==1 else ""
        for n,(a,text,ws) in enumerate(ls):
            lab=term_span(ws,label)
            if not lab:continue
            for v,u,w in amounts(text):
                if v!=target or a+u<lab[1]:continue
                year_span=date_for(ls,n,w,year) if year else None
                out.append(dict(value=v,base=(lab,(a+u,a+w)),qualified=(() if year and not year_span else
                    (lab,(a+u,a+w),year_span) if year_span else (lab,(a+u,a+w))),sourceYear=year))
    return out


def narrative_entry(ls,text):
    ts=tokenized(text);ns={v for v,_,_ in amounts(text)};options=[]
    if not ts:return options
    for i in range(len(ls)):
        ws=[w for _,_,words in ls[i:i+3] for w in words]
        if not ws:continue
        anchor=None
        for n in range(min(10,len(ts)),3,-1):
            hits=[m for k in range(len(ts)-n+1) if (m:=term_span(ws,ts[k:k+n]))]
            if hits:anchor=hits[0];break
        if not anchor:continue
        options.append(dict(value=None,base=(anchor,),qualified=(anchor,),sourceYear=""))
        for a,s,_ in ls[i:i+3]:
            for val,u,v in amounts(s):
                if val in ns:options.append(dict(value=val,base=(anchor,(a+u,a+v)),qualified=(anchor,(a+u,a+v)),sourceYear=""))
    return options


def key(pub,source):
    ls=lines(source);qa=pub["qa"];args=arguments(qa["program"]);opts={}
    narrative=pub["pre_text"]+pub["post_text"]
    for oid,text in qa["gold_inds"].items():
        kind,_,num=oid.partition("_")
        if not num.isdigit():opts[oid]=[];continue
        i=int(num)
        if kind=="table":
            opts[oid]=table_entry(ls,pub["table"],i)
        elif kind=="text":
            opts[oid]=narrative_entry(ls,narrative[i] if i<len(narrative) else text)
        else:opts[oid]=[]
    for oo in opts.values():
        for k in oo:
            assert all(0<=a<b<=len(source) for a,b in k["base"]+k["qualified"])
    by_arg={arg:[r for oo in opts.values() for r in oo if r["value"]==arg] for arg in args}
    return dict(args=sorted(args),sourceMarks=opts,byArg=by_arg)


def eval_key(key,spanlist):
    def visible(parts):
        return bool(parts) and all(any(a<=x and y<=b for a,b in spanlist) for x,y in parts)
    marks=key["sourceMarks"];args=key["byArg"]
    marked={k:any(visible(w["base"]) for w in opts) for k,opts in marks.items()}
    ordinary={k:any(visible(w["base"]) for w in opts) for k,opts in args.items()}
    qualified={k:any(visible(w["qualified"]) for w in opts) for k,opts in args.items()}
    return dict(anyProgram=any(ordinary.values()),allProgram=bool(ordinary) and all(ordinary.values()),
                allProgramQualified=bool(qualified) and all(qualified.values()),
                anyMark=any(marked.values()),allMarks=bool(marked) and all(marked.values()),
                completeJoint=bool(qualified and marked) and all(qualified.values()) and all(marked.values()))
