"""A small, typed source-table action. An expression cannot run code or name arbitrary files."""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .select import decode

MISSING={"", "—", "–", "-", "n/a", "na", "null"}
NUMBER=re.compile(r"(?P<symbol>[$£€]?)\s*(?P<value>[−+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+)\s*(?P<percent>%?)")
OP={"countRows","countDistinct","lookup","min","max","sum","avg","argmin","argmax","nth","last","difference"}
COMPARE={"eq","neq","contains","not_contains","gt","gte","lt","lte"}


def norm(v):
    return " ".join(unicodedata.normalize("NFKC", str(v)).casefold().split())


def number(v):
    text=norm(v)
    negative=text.startswith("(") and text.endswith(")")
    m=NUMBER.fullmatch(text[1:-1].strip() if negative else text)
    if not m:return None
    val=Decimal(m["value"].replace(",","").replace("−","-"))
    return (-val if negative else val),m["symbol"]+m["percent"]


def output(d):
    if isinstance(d, Decimal):
        return format(d.normalize(),"f")
    return str(d)


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode()).hexdigest()


@dataclass
class Table:
    sha: str
    head: list
    rows: list
    literal: str
    spans: dict

    @classmethod
    def read(cls,p):
        raw=Path(p).read_bytes()
        text=raw.decode()
        cells=[]; spans={};base=0
        for r,source_line in enumerate(text.splitlines(keepends=True)):
            line=source_line.removesuffix("\n").removesuffix("\r")
            x=base;fields=line.split("\t")
            cells.append([decode(v) for v in fields])
            for c, field in enumerate(fields):
                spans[r,c]=(x,x+len(field));x+=len(field)+1
            base+=len(source_line)
        head=cells[0]
        if any(len(row)!=len(head) for row in cells[1:]):
            raise ValueError("The original TSV is ragged; no rectangular calculation is certified")
        return cls(hashlib.sha256(raw).hexdigest(),head,cells[1:],text,spans)


def validate(table,p):
    if not isinstance(p,dict) or p.get("op") not in OP or set(p)-{"op","column","orderBy","filters","rightFilters","index"}:
        return False
    op=p["op"]
    def col(c):return type(c) is int and 0<=c<len(table.head)
    if op!="countRows" and not col(p.get("column")):return False
    if op in {"argmin","argmax"} and not col(p.get("orderBy")):return False
    if op=="nth" and (type(p.get("index")) is not int or p["index"]<1):return False
    if not isinstance(p.get("filters",[]),list) or not isinstance(p.get("rightFilters",[]),list):return False
    if op=="difference" and not p.get("rightFilters"):return False
    return all(isinstance(f,dict) and set(f)=={"column","operator","value"} and col(f["column"])
               and f["operator"] in COMPARE and isinstance(f["value"],str)
               for f in p.get("filters",[])+p.get("rightFilters",[]))


def matches(value, predicate):
    op=predicate["operator"];x=norm(value);y=norm(predicate["value"])
    if op in ("eq","neq"):
        a,b=number(x),number(y)
        same=x==y or (a is not None and b is not None and a[0]==b[0] and (a[1]==b[1] or not b[1]))
        return same if op=="eq" else not same
    if op=="contains":return y in x
    if op=="not_contains":return y not in x
    a,b=number(x),number(y)
    if not a or not b or (b[1] and a[1]!=b[1]):raise ValueError("incomparable predicate")
    return {"gt":a[0]>b[0], "gte":a[0]>=b[0], "lt":a[0]<b[0],"lte":a[0]<=b[0]}[op]


def execute(t,p,visible=None):
    """Rows are physical TSV data rows, zero-indexed internally. External citations are R1C1."""
    def failure(reason):
        return {"answer":None,"certificate":False,"reason":reason}
    if p is None:return failure("planner declined")
    if not validate(t,p):return failure("invalid typed expression")
    op=p["op"];cols=p.get("filters",[]);uses={};covered=set();matched=[];right=[]
    def cell(r,c):
        if visible is not None and (r+1,c) not in visible:raise KeyError((r,c))
        v=t.rows[r][c]
        uses[r,c]=v
        return v
    all_rows=set(range(len(t.rows)))
    present=all_rows if visible is None else {r-1 for r,c in visible if r>0}
    complete=True
    def accepted(r,fs):
        # Fetch every predicate needed for a row. The proof never assumes an unread cell.
        values=[cell(r,f["column"]) for f in fs]
        return all(matches(v,f) for v,f in zip(values,fs,strict=True))
    def selected_values(rows,c):
        nonlocal complete
        values=[]
        for r in rows:
            try:values.append((r,cell(r,c)))
            except KeyError:complete=False
        return values
    try:
        for r in sorted(present):
            try:
                good=accepted(r,cols)
                other=accepted(r,p["rightFilters"]) if op=="difference" else False
            except KeyError:
                complete=False;continue
            covered.add(r)
            if good:matched.append(r)
            if other:right.append(r)
        complete=complete and covered==all_rows
        if op=="countRows":
            ans=[str(len(matched))]
        elif op=="difference":
            if len(matched)!=1 or len(right)!=1:return failure("difference needs one row on either side")
            try:a,b=number(cell(matched[0],p["column"])),number(cell(right[0],p["column"]))
            except KeyError:return failure("missing operand in received text")
            if not a or not b or a[1]!=b[1]:return failure("incomparable operands")
            ans=[output(a[0]-b[0])]
        else:
            ordering=op in {"argmin","argmax"}
            vals=selected_values(matched,p["orderBy"] if ordering else p["column"])
            if op=="countDistinct":ans=[str(len({norm(v) for _,v in vals if norm(v) not in MISSING}))]
            elif op=="lookup":
                unique={norm(v):v for _,v in vals if norm(v) not in MISSING}
                if len(unique)!=1:return failure("lookup not unique in available rows")
                ans=list(unique.values())
            elif op in ("nth","last"):
                n=(p["index"]-1) if op=="nth" else len(vals)-1
                if not 0<=n<len(vals):return failure("row position not available")
                ans=[vals[n][1]]
            else:
                pairs=[(r,number(v)) for r,v in vals if norm(v) not in MISSING]
                if not pairs or any(a is None for _,a in pairs) or len({a[1] for _,a in pairs})!=1:
                    return failure("non-numeric or inconsistent units")
                values=[a[0] for _,a in pairs]
                if ordering:
                    extremum=(min if op=="argmin" else max)(values)
                    chosen=[r for r,a in pairs if a[0]==extremum]
                    ans=list(dict.fromkeys(v for _,v in selected_values(chosen,p["column"])))
                    if not ans:return failure("missing returned extremum cell")
                else:
                    fn={"min":min,"max":max,"sum":sum,"avg":lambda seq:sum(seq)/len(seq)}[op]
                    ans=[output(fn(values))]
    except ValueError as exc:
        return failure(str(exc))
    # A row count reads the table's complete row address inventory, even when it needs no values.
    inputs=[[f"R{r+2}C{c+1}",v] for (r,c),v in sorted(uses.items())]
    certificate=dict(tableSHA256=t.sha,expression=p,headers=t.head,sourceDataRows=len(t.rows),inspectedRows=[r+2 for r in sorted(covered)],
                     matchingRows=[r+2 for r in matched],rightMatchingRows=[r+2 for r in right],inputCells=inputs,answer=ans,
                     coverageComplete=complete)
    return {"answer":ans,"certificate":complete,"reason":"complete source" if complete else "partial source",
            "receipt":certificate,"receiptSHA256":digest(certificate)}
