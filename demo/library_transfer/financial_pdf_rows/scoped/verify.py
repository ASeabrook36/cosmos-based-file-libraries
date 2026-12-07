"""Replay activated value/period addresses against PDF word boxes and blind original-page images."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from time import sleep
from xml.etree import ElementTree

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, index as filing
from demo.library_transfer.financial_pdf_rows import index
from . import certify,scan

RULE = ("Review the actual PDF image linked in each case. Use original text and geometry to decide whether the value shown belongs "
    "to the selected row label and is printed under the proposed year. Also check whether the offered original unit line applies to this "
    "specific value, including exceptions for per-share, percentage, shares or ratios. Use yes/no/uncertain for row and year. For unit "
    "use yes/no/uncertain/absent; a missing unit is not a proven erroneous statement. If an explicit cell-local % contradicts a "
    "printed dollars line, mark the supplied unit no and explain. Ignore the substantive question; no benchmark answers or search results "
    "are supplied. Save an array of {id,row,year,unit,reason}.")


def text_terms(s):
    return re.findall(r"[a-z0-9]+",s.casefold())


def scalar(s):
    if s.strip() in {"-","−","–","—","--"}:return "zero-dash"
    s=re.sub(r"[$€£%,()\s,+]","",s.strip()).replace("−","-")
    s=s.lstrip("-")
    if not s:return None
    return s if re.fullmatch(r"(?:\d+\.\d+|\d+|\.\d+)",s) else None


def exact_terms(wanted,words):
    n=len(wanted)
    return bool(n and any(words[i:i+n]==wanted for i in range(len(words)-n+1)))


@lru_cache(maxsize=300)
def bbox(blob,pg):
    pdf=prepare.TEMP/"pdfs"/(blob+".pdf")
    output=subprocess.run([prepare.tool("pdftotext"),"-f",str(pg+1),"-l",str(pg+1),"-bbox",str(pdf),"-"],capture_output=True,check=True)
    root=ElementTree.fromstring(output.stdout);words=[]
    for el in root.iter():
        if el.tag.split("}")[-1]!="word":continue
        txt=el.text or "";y=(float(el.attrib["yMin"])+float(el.attrib["yMax"]))/2
        words.append((y,float(el.attrib["xMin"]),float(el.attrib["xMax"]),txt))
    result=[]
    for w in sorted(words):
        if result and abs(w[0]-result[-1][0][0])<=2.0:result[-1].append(w)
        else:result.append([w])
    return [sorted(row,key=lambda w:w[1]) for row in result]


def word_sequence(line, forms):
    out=[];j=0
    for word in line:
        if j>=len(forms):break
        if scalar(word[3])==forms[j]:out.append(word);j+=1
    return out if len(out)==len(forms) else []


def check_page(blob,pg,label,all_cells,chosen):
    lines=bbox(blob,pg);names=text_terms(label);row_values=[scalar(c["value"]) for c in all_cells]
    if None in row_values:return "unresolved value transcription"
    candidates=[]
    for j,line in enumerate(lines):
        ts=text_terms(" ".join(w[3] for w in line))
        if not exact_terms(names,ts):continue
        vals=word_sequence(line,row_values)
        if vals:candidates.append((j,vals))
    if len(candidates)!=1:return "unresolved physical row" if not candidates else "nonunique physical row"
    j,amount=candidates[0]; ys=[str(x["year"]) for x in all_cells]
    for line in reversed(lines[:j]):
        heads=word_sequence(line,ys)
        if not heads:continue
        idx=next(i for i,v in enumerate(all_cells) if v["valueRange"]==chosen["valueRange"])
        x=amount[idx][2]; ds=sorted((abs(x-w[2]),i) for i,w in enumerate(heads))
        if len(ds)<2 or ds[1][0]-ds[0][0]<2:return "unresolved column geometry"
        if ds[0][1]!=idx:return "different year is physically closest"
        if ds[0][0]>max(18,min(abs(v[2]-heads[idx][2]) for i,v in enumerate(heads) if i!=idx)*0.48):
            return "unresolved column geometry"
        return "same printed year supported by word boxes"
    return "unresolved printed header"


def original_material(kind):
    seal=study.read(scan.OUT/(kind+"-search.json"));docs=study.read(prepare.OUT/"documents.json")
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);cd=sqlite3.connect(f"file:{certify.DB}?mode=ro",uri=True)
    seen={};traces=[]
    for key,sha in seal["receipts"].items():
        f=scan.OUT/kind/(key+".json.gz");assert study.filehash(f)==sha
        pkt=json.loads(gzip.decompress(f.read_bytes()))
        for loc,trace in pkt["trace"].items():
            for row in trace["seeds"]:
                d,p=row["doc"],row["page"];doc=docs[d];blob=doc["gitBlob"];uid=row["row"]
                for c in row["certifiedRequestedCells"]:
                    a,b=c["valueRange"]
                    shown=bool(c["sourceUnit"] and c["sourceUnit"] in row["contexts"])
                    ident=(blob,p,a,b,c["year"],shown)
                    if ident not in seen:
                        src=filing.pages(blob)[p]
                        rr=db.execute("select label,a,b from coords where id=?",(uid,)).fetchone()
                        all_cells=json.loads(cd.execute("select payload from cells where row=?",(uid,)).fetchone()[0])
                        assert src[a:b]==c["value"]
                        res=check_page(blob,p,rr[0],all_cells,c)
                        u=c["sourceUnit"];text=src[u[0]:u[1]].strip() if shown else None
                        seen[ident]=dict(id=hashlib.sha256(json.dumps(ident).encode()).hexdigest()[:16],
                            source=doc["id"],blob=blob,page=p+1,originalRow=src[rr[1]:rr[2]].strip(),label=rr[0],
                            proposedYear=c["year"],proposedValue=c["value"],proposedUnit=text,physicalYearCheck=res,
                            scaledUnitCheck=c["unitCheck"] if shown else "no scale supplied",yearRange=c["yearRange"],valueRange=c["valueRange"])
                    traces.append(dict(case=key,locator=loc,id=seen[ident]["id"]))
    cd.close();db.close();return list(seen.values()),traces


def host(kind):
    out=scan.OUT;dir=out/"value-audit";dir.mkdir(exist_ok=True)
    study.write_once(dir/"verification-lock-v2.json",dict(code=study.filehash(Path(__file__)),detector=study.filehash(out/"assignments.json"),
        search=study.filehash(out/"reader-lock.json"),physicalCheck="Independently replay original PDF word bounding boxes. A candidate needs the exact row label and complete ordered cell-value sequence on a unique physical line, an actual year header above with matching sequence, and a single unambiguous nearest year in point coordinates. This verifies a second physical representation, using Poppler for both. It does not judge source-unit semantics or question relevance.",
        manualSample="Original BM25 printed-year activations only, 20 distinct original PDF files if available, selected by salted hash of original revision/physical page/cell. Sample distinct sources with an offered group unit in the first ten where possible; fill from others, then from other distinct sources. Hash-split to two independent reviewers." ))
    while not (out/(kind+"-search.json")).exists():sleep(10)
    vals,traces=original_material(kind);by_id={x["id"]:x for x in vals}
    summary={}
    for tag in scan.VARIANTS:
        ids=[x["id"] for x in traces if x["locator"]==tag]
        summary[tag]=dict(activations=len(ids),unique=len(set(ids)),year=dict(Counter(by_id[k]["physicalYearCheck"] for k in ids)),
                          units=dict(Counter(by_id[k]["scaledUnitCheck"] for k in ids)))
    study.write_once(dir/(kind+"-physical-replay.json"),dict(physicalValues=vals,activated=traces,byLocator=summary,
              distinction="Per-value physical agreement, conflicts and unresolved counts; only the separate independent image sample audits actual full semantic units."))
    if kind!="bm25":return
    eligible={x["id"] for x in traces if x["locator"]=="printedYear"};available=[x for x in vals if x["id"] in eligible]
    rkey=lambda c:hashlib.sha256(("pdf-qualified-actual-cell-v1/"+c["id"]).encode()).hexdigest()
    sorted_vals=sorted(available,key=rkey);selected=[];blobs=set()
    for group,n in (([x for x in sorted_vals if x["proposedUnit"]],10),([x for x in sorted_vals if not x["proposedUnit"]],20),(sorted_vals,20)):
        for row in group:
            if len(selected)>=n:break
            if row["blob"] in blobs:continue
            blobs.add(row["blob"]);selected.append(row)
    imgs=dir/"pages";imgs.mkdir(exist_ok=True);cards=[[],[]]
    for i,x in enumerate(sorted(selected,key=lambda c:hashlib.sha256(("pdf-qualified-reviewer/"+c["id"]).encode()).hexdigest())):
        img=imgs/(x["id"]+".png");pdf=prepare.TEMP/"pdfs"/(x["blob"]+".pdf")
        assert prepare.blob(pdf.read_bytes())==x["blob"]
        subprocess.run([prepare.tool("pdftoppm"),"-f",str(x["page"]),"-l",str(x["page"]),"-scale-to","1600","-png","-singlefile",str(pdf),str(img.with_suffix(""))],
                        capture_output=True,check=True)
        cards[i%2].append({k:x[k] for k in ("id","source","page","originalRow","label","proposedYear","proposedValue","proposedUnit")}|dict(pageImage=str(img.relative_to(dir)),imageSHA=study.filehash(img)))
    for i,a in enumerate(cards,1):study.write_once(dir/f"blind-{i}.json",dict(rubric=RULE,cases=a))
    print("Raw activated values verified",summary,"blind original images",list(map(len,cards)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("kind",choices=["bm25","hybrid"]);host(p.parse_args().kind)
