"""Independent, read-only native receipt checks; never execute a proposed query or source code."""

import csv
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import operator
import re
from datetime import date, time
import unicodedata
from zipfile import ZipFile
from xml.etree import ElementTree

from openpyxl import load_workbook

from demo.library_transfer.worksurface import reserve


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC",str(value)).strip().casefold().split())


def spelling(value):
    if value is None:
        return ""
    if isinstance(value,(date,time)):
        return value.isoformat()
    return str(value)


def digest(value):
    return reserve.sha(json.dumps(value,separators=(",",":"),ensure_ascii=False).encode())


@lru_cache(maxsize=12)
def native_grid(path, revision, sheet):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != revision:
        raise ValueError("changed original")
    suffix = Path(path).suffix.lower()
    if suffix == ".xlsx":
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            if sheet is None and len(wb.sheetnames)==1:
                sheet=wb.sheetnames[0]
            if sheet not in wb.sheetnames:
                raise ValueError("unresolved worksheet")
            return tuple(tuple(row) for row in wb[sheet].values)
        finally:
            wb.close()
    if suffix in (".csv",".tsv"):
        codec = "utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        text = raw.decode(codec)
        delimiter = "\t" if suffix==".tsv" else ","
        return tuple(tuple(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter))
    raise ValueError("original format outside independent grid reader")


def decimal(value):
    if value is None or isinstance(value,bool):
        return None
    try:
        amount=Decimal(str(value).strip().replace(",",""))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def quantity(value):
    text=normalize(value)
    neg=text.startswith("(") and text.endswith(")")
    if neg:text=text[1:-1].strip()
    m=re.fullmatch(r"([$£€]?)\s*([+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))\s*(%?)",text)
    if not m:return None
    amount=Decimal(m[2].replace(",","").replace("−","-"))
    return (-amount if neg else amount),m[1]+m[3]


def same(a,b):
    if isinstance(a,list) or isinstance(b,list):
        return isinstance(a,list) and isinstance(b,list) and len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    aa,bb=decimal(a),decimal(b)
    return (abs(aa-bb)<=Decimal("0.000000001") if aa is not None and bb is not None
            else normalize(a)==normalize(b))


def named_column(headers, column):
    matches=[i for i,name in enumerate(headers) if name is not None and normalize(name)==normalize(column)]
    return matches[0] if len(matches)==1 else None


def measure(rows,headers,op,column):
    # Reject unnamed or ambiguous columns. Count rows is the sole schema-free operation.
    if op=="count_rows":
        return len(rows)
    which=named_column(headers,column)
    if which is None:
        raise ValueError("ambiguous column")
    vals=[r[which] if which<len(r) else None for r in rows]
    nonempty=[v for v in vals if v is not None and normalize(v) not in {"","—","–","-","n/a","na","null"}]
    if op=="count_nonempty":
        return len(nonempty)
    if op=="count_distinct":
        return len({normalize(v) for v in nonempty})
    if op=="lookup":
        if len({normalize(v) for v in nonempty})!=1:raise ValueError("non-unique lookup")
        return nonempty[0]
    nums=[quantity(v) for v in nonempty]
    if not nums or any(v is None for v in nums) or len({v[1] for v in nums})!=1:
        raise ValueError("non-numeric amount")
    nums=[v[0] for v in nums]
    if op=="sum":return sum(nums)
    if op=="average":return sum(nums)/len(nums)
    if op=="min":return min(nums)
    if op=="max":return max(nums)
    raise ValueError("unsupported calculation")


def predicate_matches(row, filters):
    for f in filters:
        col=f["column"]
        if type(col) is not int or not 0<=col<len(row):
            raise ValueError("predicate column invalid")
        v,w=normalize(row[col]),normalize(f["value"])
        condition=f.get("operator",f.get("op"))
        if condition in {"eq","neq"}:
            a,b=quantity(v),quantity(w)
            equivalent=v==w or (a is not None and b is not None and a[0]==b[0] and (not b[1] or a[1]==b[1]))
            ok=equivalent if condition=="eq" else not equivalent
        elif condition=="contains":ok=w in v
        elif condition=="not_contains":ok=w not in v
        elif condition in ("gt","lt","lte","gte"):
            a,b=quantity(v),quantity(w)
            if a is None or b is None or (b[1] and a[1]!=b[1]):
                raise ValueError("numeric predicate could not be independently reproduced")
            ok={"gt":operator.gt,"lt":operator.lt,"gte":operator.ge,"lte":operator.le}[condition](a[0],b[0])
        else:
            raise ValueError("unknown predicate")
        if not ok:return False
    return True


def original_scalar(path,loc):
    raw=path.read_bytes()
    if loc.get("type") in {"text","json"}:
        encoding="utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        text=raw.decode(encoding)
        a,b=loc["start"],loc["end"]
        if not 0<=a<b<=len(text):
            raise ValueError("field offsets invalid")
        val=text[a:b]
        if loc["type"]=="json" and val.startswith('"'):
            return str(json.loads(val))
        return val
    raise ValueError("field locator not independently supported")


def simple_result(row,path,proof):
    op=proof["operation"]
    spots=proof.get("locations") or []
    if op in ("countSheets","listSheets") and path.suffix.lower()==".xlsx":
        wb=load_workbook(path,read_only=True,data_only=True,keep_links=False)
        try: values=[s.title for s in wb.worksheets]
        finally: wb.close()
        if values!=[loc.get("sheet") for loc in spots]:
            raise ValueError("sheet inventory differs")
    elif op in ("countFields","listFields"):
        if not spots:
            raise ValueError("missing header source coordinates")
        grid=native_grid(str(path),row["sha256"],spots[0].get("sheet"))
        rr=spots[0]["row"]
        if not 1<=rr<=len(grid) or any(s.get("row")!=rr or s.get("sheet")!=spots[0].get("sheet") for s in spots):
            raise ValueError("header row unresolved")
        native_cols=[i+1 for i,x in enumerate(grid[rr-1]) if spelling(x).strip()]
        if native_cols != [s["column"] for s in spots]:
            raise ValueError("incomplete original fields")
        values=[spelling(grid[rr-1][i-1]) for i in native_cols]
    elif op=="fieldLookup" and len(spots)==2:
        values=[original_scalar(path,loc) for loc in spots]
    else:
        raise ValueError("operation outside independent source replay")
    if digest(values)!=proof.get("valuesSHA256"):
        raise ValueError("simple source value digest differs")
    if op=="fieldLookup":return values[-1]
    return len(values) if op.startswith("count") else values


def native_quote(path, doc, a, b, pattern):
    raw=path.read_bytes()
    if path.suffix.lower() in {".txt",".md",".json",".py",".java",".html",".xml"}:
        encodings=["utf-16"] if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else ["utf-8-sig","cp1252"]
        for enc in encodings:
            try: text=raw.decode(enc)
            except UnicodeError: continue
            if text==doc["text"]:
                return pattern.fullmatch(text[a:b]) is not None
            return pattern.search(text) is not None
    if path.suffix.lower() in {".csv",".tsv",".xlsx"}:
        for atom in doc["atoms"]:
            if atom["start"]<=a<b<=atom["end"]:
                loc=atom["location"]
                if "row" not in loc or "column" not in loc:continue
                grid=native_grid(str(path),doc["revision"],loc.get("sheet"))
                value=spelling(grid[loc["row"]-1][loc["column"]-1])
                return pattern.search(value) is not None
    if path.suffix.lower()==".docx":
        with ZipFile(io.BytesIO(raw)) as arch:
            xml=ElementTree.fromstring(arch.read("word/document.xml"))
            w="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            return any(pattern.search("".join(part.text or "" for part in node.iter(w+"t")))
                       for node in xml.iter(w+"p"))
    return False


def quote_receipt(panel, proposal, doc_by_id, docs, manifest):
    proof=proposal["proof"]
    s=proof["source"]
    doc=doc_by_id.get(s)
    if not doc or doc["revision"]!=proof["revision"] or s not in manifest:
        return {"status":"revision_mismatch"}
    a,b=proof["start"],proof["end"]
    claimed=proof["literal"]
    pattern=re.compile(r"(?<!\w)"+r"\s+".join(re.escape(word) for word in claimed.split())+r"(?!\w)",re.I)
    piece=doc["text"][a:b]
    if not 0<=a<b<=len(doc["text"]) or not pattern.fullmatch(piece) or digest(piece)!=proof["valuesSHA256"]:
        return {"status":"quote_does_not_reopen"}
    accessible=[d for d in docs if d["status"]!="opaque"]
    hits=[d["id"] for d in accessible if pattern.search(d["text"])]
    details={"searchedSourceProjections":len(accessible),"opaqueExcluded":len(docs)-len(accessible),
             "competingFilesWithLiteral":len(hits)-int(s in hits),"extent":"all available source text"}
    if hits!=[s] or proposal["answer"]!=Path(doc["title"]).name:
        return dict(status="different_value",**details)
    path=reserve.CACHE/"input"/panel/manifest[s]["path"]
    if reserve.sha(path.read_bytes())!=doc["revision"]:
        return dict(status="revision_mismatch",**details)
    return dict(status="verified" if native_quote(path,doc,a,b,pattern) else "projection_only",**details)


def check(panel, proposal, manifest):
    proof=proposal.get("proof")
    if not isinstance(proof,dict):
        return {"status":"missing_receipt"}
    sources=proposal.get("sourceIds") or []
    if len(sources)!=1 or sources[0] not in manifest:
        return {"status":"multiple_or_unbound_sources"}
    row=manifest[sources[0]];path=reserve.CACHE/"input"/panel/row["path"]
    if proof.get("revision")!=row["sha256"] or reserve.sha(path.read_bytes())!=row["sha256"]:
        return {"status":"revision_mismatch"}
    if proof.get("source") not in (row["path"],row["source_id"],Path(row["path"]).name):
        return {"status":"source_identity_mismatch"}
    kind=proof.get("operation")
    try:
        if kind in {"countSheets","listSheets","countFields","listFields","fieldLookup"}:
            value=simple_result(row,path,proof)
            return {"status":"verified" if same(value,proposal.get("answer")) else "different_value"}
        grid=native_grid(str(path),row["sha256"],proof.get("sheet"))
        h,start,end=(int(proof[k]) for k in ("headerRow","firstRow","lastRow"))
        if not 1<=h<start<=end<=len(grid):
            raise ValueError("invalid bounds")
        if start!=h+1 or any(any(v is not None and str(v).strip() for v in r) for r in grid[end:]):
            raise ValueError("unverified table boundaries")
        block=grid[start-1:end]
        if proof.get("rows")!=len(block):
            raise ValueError("row count differs")
        headers=proof.get("columns")
        if headers:
            mapping=[named_column(grid[h-1],c) for c in headers]
            if None in mapping or len(set(mapping))!=len(mapping):
                raise ValueError("unresolvable original table fields")
            if [i for i,v in enumerate(grid[h-1]) if spelling(v).strip()] != mapping:
                raise ValueError("original contains additional headers")
            projected=[[spelling(r[j]) if j<len(r) else "" for j in mapping] for r in block]
            if digest({"data":projected,"columns":headers,"rows":list(range(start,end+1))})!=proof["valuesSHA256"]:
                raise ValueError("entire native grid digest differs")
        else:
            projected=block;headers=grid[h-1]
        filtered=[r for r in projected if predicate_matches(r,proof.get("predicate") or [])]
        if "matchCount" in proof and len(filtered)!=proof["matchCount"]:
            raise ValueError("predicate coverage differs")
        col=proof.get("column")
        if type(col) is int:
            if not 0<=col<len(headers):
                raise ValueError("operand column invalid")
            col=headers[col]
        operation={"countRows":"count_rows","countDistinct":"count_distinct","avg":"average"}.get(kind,kind)
        expr=proof.get("expression") or {}
        ci=named_column(headers,col) if col is not None else None
        if kind in {"argmin","argmax"}:
            order=expr.get("orderBy")
            if ci is None or type(order) is not int or not 0<=order<len(headers):
                raise ValueError("unbound ordering column")
            ordered=[(quantity(r[order]),r[ci]) for r in filtered if normalize(r[order]) not in {"","—","–","-","n/a","na","null"}]
            if not ordered or any(n is None for n,_ in ordered) or len({n[1] for n,_ in ordered})!=1:
                raise ValueError("incomparable ordering operands")
            extreme=(min if kind=="argmin" else max)(n[0] for n,_ in ordered)
            answer=list(dict.fromkeys(v for n,v in ordered if n[0]==extreme))
            value=answer[0] if len(answer)==1 else answer
        elif kind in {"nth","last"}:
            pos=expr.get("index",len(filtered))
            if ci is None or type(pos) is not int or not 1<=pos<=len(filtered):
                raise ValueError("unbound source position")
            value=filtered[pos-1][ci]
        elif kind=="difference":
            right=[r for r in projected if predicate_matches(r,expr.get("rightFilters") or [])]
            if ci is None or len(filtered)!=1 or len(right)!=1:
                raise ValueError("non-unique subtraction operands")
            left_value,right_value=quantity(filtered[0][ci]),quantity(right[0][ci])
            if left_value is None or right_value is None or left_value[1]!=right_value[1]:
                raise ValueError("incomparable subtraction operands")
            value=left_value[0]-right_value[0]
        else:
            value=measure(filtered,headers,operation,col)
    except (ValueError,KeyError,TypeError,UnicodeError) as exc:
        return {"status":"revision_only","reason":str(exc)}
    answer=proposal.get("answer")
    if isinstance(answer,dict):
        answer=answer.get("value")
    return {"status":"verified" if same(value,answer) else "different_value"}
