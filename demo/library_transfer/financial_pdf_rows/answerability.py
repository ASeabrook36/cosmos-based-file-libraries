"""Test whether returned original ranges contain one source-aligned amount and its qualifiers."""
import argparse
import gzip
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from time import sleep

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, score as original, search as base
from demo.library_transfer.geometry.report import table
from . import index, physical, search
from .answerability_audit import OUT

NUM = re.compile(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?(?![\d.])")
FY = re.compile(r"\bFY\s*['’]?\s*((?:19|20)\d{2}|\d{2})(?!\d)", re.I)
SCALE = re.compile(r"\b(?:thousands?|millions?|billions?)\b", re.I)
MONEY = re.compile(r"\bUS\s*D(?:ollars?)?\b|\bU\.?S\.?\s+dollars?\b|\bdollars?\b|\$", re.I)
PERCENT = re.compile(r"\bpercent(?:age)?\b|%", re.I)
ADDITIONAL_PERIOD = re.compile(r"\b(?:Q[1-4]|first quarter|second quarter|third quarter|fourth quarter|quarters?|months?|January|February|March|April|May|June|July|August|September|October|November|December)\b", re.I)
NAMES = ("labelValue","qualified","qualifiedEveryYear","qualifiedUnit","qualifiedUnitEveryYear")
ARMS = ("flat190","near190","flat425","near425","seedHeaders","seedNearby","globalHeaders","globalNearby")


def years(text):
    full = {int(m[0]) for m in physical.YEAR.finditer(text)}
    return full | {n if n>=1900 else 1900+n if n>=70 else 2000+n for m in FY.finditer(text) if (n:=int(m[1]))>=0}


def string_numbers(text):
    return {m[0].replace(",","").rstrip(".") for m in NUM.finditer(text)}


def witnesses(q, docs, by_id, by_blob, pages, db):
    need_years = years(q["question"]); qwords=search.content_words(q["question"])
    unit_matchers = [matcher for matcher in (SCALE,MONEY,PERCENT) if matcher.search(q["question"])]
    found=[]
    for (blob,p),excerpt in original.evidence(q,by_id):
        d=by_blob[blob]; raw=pages[d,p]["text"]; words=" "+" ".join(original.wordseq(excerpt))+" "
        nums=string_numbers(excerpt)
        for uid,a,b,label,ctx_raw in db.execute("select id,a,b,label,context from coords where doc=? and page=?",(d,p)):
            label_words=" ".join(original.wordseq(label))
            if not qwords.intersection(search.content_words(label)) or not label_words or " "+label_words+" " not in words:continue
            line=raw[a:b];fields=list(physical.FIELD.finditer(line));label_span=(a+fields[0].start(),a+fields[0].end())
            ctx=json.loads(ctx_raw); header=ctx.get("header")
            hdr=[] if not header else [(int(m[0]),(header[1]+m.start(),header[1]+m.end()),m.end()) for m in physical.YEAR.finditer(raw[header[1]:header[2]])]
            unit_spans=[]
            for matcher in unit_matchers:
                where=[(a,b)]+[(z[1],z[2]) for z in ctx.values()]
                unit_spans.append(sorted({(u+m.start(),u+m.end()) for u,v in where for m in matcher.finditer(raw[u:v])}))
            for field in fields[1:]:
                if not physical.NUM.fullmatch(field[0]):continue
                fnums=string_numbers(field[0])
                if not fnums&nums or physical.YEAR.fullmatch(field[0]):continue
                order=sorted((abs(end-field.end()),year,span) for year,span,end in hdr)
                matched=order[0] if order and order[0][0]<=15 and (len(order)==1 or order[0][0]!=order[1][0]) else None
                year,yspan=(matched[1],matched[2]) if matched else (None,None)
                found.append(dict(row=uid,address=(blob,p),label=label_span,value=(a+field.start(),a+field.end()),
                    year=year,yearSpan=yspan,units=unit_spans))
    return need_years,unit_matchers,found


def addresses(blocks, docs):
    result=defaultdict(list)
    for block in blocks:
        for (d,p),a,b in block:result[docs[d]["gitBlob"],p].append((a,b))
    for k,v in list(result.items()):
        merged=[]
        for a,b in sorted(v):
            if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:merged.append((a,b))
        result[k]=merged
    return result


def evaluate(need,found,spans=None,rows=None):
    result=dict.fromkeys(NAMES,False); qualified=set();with_unit=set()
    for w in found:
        if rows is not None and w["row"] not in rows:continue
        if spans is None: covered=lambda interval: True
        else:
            available=spans.get(w["address"],[])
            covered=lambda interval: any(a<=interval[0] and interval[1]<=b for a,b in available)
        if not covered(w["label"]) or not covered(w["value"]):continue
        result["labelValue"]=True
        if need and (w["year"] not in need or not covered(w["yearSpan"])):continue
        qualified.add(w["year"])
        if all(any(covered(interval) for interval in group) for group in w["units"]):with_unit.add(w["year"])
    result.update(qualified=bool(qualified),qualifiedEveryYear=bool(qualified) and need<=qualified,
                  qualifiedUnit=bool(with_unit),qualifiedUnitEveryYear=bool(with_unit) and need<=with_unit)
    return result


def counts(rows,k,mode="arms"):
    return {m:sum(r[mode][k][m] for r in rows) for m in NAMES}


def run(kind):
    while not (index.OUT/(kind+"-search.json")).exists():sleep(15)
    study.write_once(OUT/"content-lock-v3.json",dict(code=study.filehash(Path(__file__)),
        protocol=study.filehash(Path(__file__).with_name("answerability_protocol.md")),source=study.filehash(prepare.QUEST)))
    docs=study.read(prepare.OUT/"documents.json");by_id={r["id"]:r for r in docs};by_blob={r["gitBlob"]:i for i,r in enumerate(docs)}
    pages=base.PageView(docs);db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);qmap={q["financebench_id"]:q for q in prepare.read_lines(prepare.QUEST)}
    own=study.read(index.OUT/(kind+"-search.json"))
    ordinary={w:study.read(prepare.OUT/f"{kind}-search-{w}.json") for w in (190,425)}
    rows=[]
    for uid,sha in own["packets"].items():
        q=qmap[uid]; need,units,found=witnesses(q,docs,by_id,by_blob,pages,db)
        r=dict(id=uid,years=sorted(need),additionalPeriod=bool(ADDITIONAL_PERIOD.search(q["question"])),requiresExplicitUnits=bool(units),
               possible=evaluate(need,found),arms={},selectedRow={},views={})
        for w,s in ordinary.items():
            f=prepare.TEMP/f"{kind}-rank-v2-{w}"/(uid+".json.gz");assert study.filehash(f)==s["receipts"][uid]
            packet=json.loads(gzip.decompress(f.read_bytes()))
            for arm in ("flat","near"):
                view=packet["views"][arm]
                r["arms"][arm+str(w)]=evaluate(need,found,addresses(view["blocks"],docs))
        f=index.OUT/kind/(uid+".json.gz");assert study.filehash(f)==sha
        for loc,v in json.loads(gzip.decompress(f.read_bytes()))["results"].items():
            selected={(docs[z["doc"]]["gitBlob"],z["page"],z["line"]) for z in v["seeds"]}
            # Duplicate catalog entries can identify the very same source row under a different integer id.
            ids=set()
            for blob,p,line in selected:
                ids.update(row[0] for row in db.execute("select id from coords where doc=? and page=? and line=?",(by_blob[blob],p,line)))
            for method in ("headers","nearby"):
                arm=loc+method.title();bl=v[method]["blocks"]
                r["arms"][arm]=evaluate(need,found,addresses(bl,docs))
                r["selectedRow"][arm]=evaluate(need,found,addresses(bl[:len(v["seeds"])],docs),ids)
            r["views"][loc]=len(v["seeds"])
        rows.append(r)
    assert len(rows)==138
    elig={k:sum(r["possible"][k] for r in rows) for k in NAMES}
    arms={a:counts(rows,a) for a in ARMS}
    chosen={a:counts(rows,a,"selectedRow") for a in ARMS[4:]}
    res=dict(kind=kind,n=len(rows),queriesWithRecordedYears=sum(bool(r["years"]) for r in rows),
        queriesWithAdditionalPeriod=sum(r["additionalPeriod"] for r in rows),queriesWithExplicitUnits=sum(r["requiresExplicitUnits"] for r in rows),
        available=elig,arms=arms,selected=chosen,rows=rows,reader=study.filehash(index.OUT/(kind+"-search.json")),
        design=study.filehash(OUT/"content-lock-v3.json"))
    study.write_once(OUT/(kind+"-verified-content.json"),res)
    out=["# Do the visible amounts have a printed label and year?",f"All {len(rows)} original questions, including {res['queriesWithRecordedYears']} with explicit years, {res['queriesWithExplicitUnits']} asking about a numerical scale, currency or percentage, and {res['queriesWithAdditionalPeriod']} with additional month or quarter wording. The checks below validate the returned printed year. A quarter, calculation or definition may still be missing.","| Source in view | Matched labeled amount | Plus requested year if stated | All stated years | Also printed unit(s) | All stated years and unit(s) |","| --- | ---: | ---: | ---: | ---: | ---: |"]
    for k,v in [("Possible on a publisher-marked page",elig),*arms.items(),*((a+" (actual row openings)",c) for a,c in chosen.items())]:
        out.append("| "+" | ".join([k,*[str(v[m]) for m in NAMES]])+" |")
    out.extend(["","Counts are questions with at least one eligible original operand. Matched labels and amounts can occur incidentally in large published excerpts. Other reports can contain genuinely equivalent answers. The actual row openings exclude ordinary passage fill and must contain a selected row's own original characters, with correct currency or scaling still subject to the separate PDF image audit. The estimates measure the opportunity to attach context in this library. They are not verified answer scores.", "","[Source protocol](../../../../demo/library_transfer/financial_pdf_rows/answerability_protocol.md)"])
    (OUT/(kind+"-verified-content.md")).write_text("\n".join(out)+"\n")
    db.close();print(kind,elig,chosen,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("kind",choices=["bm25","hybrid"]);run(parser.parse_args().kind)
