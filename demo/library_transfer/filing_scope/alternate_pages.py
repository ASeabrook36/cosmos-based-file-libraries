"""Source-locked supplemental page groups and literal operand checks, independent of passage ranking."""
import gzip
import json
from pathlib import Path
import re
import time
from collections import Counter,defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from . import prepare
from .source_validation import pages

OUT=prepare.OUT/"acknowledged-alternatives"
M=r"\bin\s+millions\b"
# Each expression denotes an original value/qualifier or one labeled amount on its actual original row.
CLAUSES={
    "00746":[r"January\s+28,\s*2023",r"Securities registered pursuant to Section 12\(b\)",r"Common stock, par value",r"NASDAQ Global Select Market",r"Section 12\(g\) of the Act:\s*None"],
    "03471":[r"\b2020\b",r"Total current assets[^\n]*5,121\.3",r"Total current liabilities[^\n]*7,491\.5"],
    "00288":[r"July\s+29,?\s+2023",r"January\s+28,?\s+2023",r"Cash and cash equivalents[^\n]*1,093[^\n]*1,874"],
    "04700":[M,r"\b2016\b",r"Total cost of revenue[^\n]*32,780"],
    "08286":[M,r"\b2019\b",r"Net income\s+\$?[^\n]*11,588"],
    "01912":[r"full year 2022",r"Las Vegas Strip Resorts",r"increase of 77%",r"Regional Operations",r"increase of 12%",r"MGM China",r"decrease of 44%"],
    "00080":[M,r"\b2022\b",r"Total current assets[^\n]*57,517",r"Total current liabilities[^\n]*45,101"],
    "02024":[M,r"Pension Benefits",r"Health Care and Life",r"2024[^\n]*1,097[^\n]*862"],
    "00070":[M,r"\b2022\b",r"Total current assets[^\n]*1,250",r"Total current liabilities[^\n]*2,811"],
    "00705":[r"May\s+26,\s*2023",r"3,800,000,000\s+five year unsecured revolving credit agreement",r"4,200,000,000\s+five year unsecured revolving credit agreement"],
    "01009":[r"North America",r"Latin America",r"Europe",r"Africa, Middle East and South Asia",r"Asia Pacific, Australia and New Zealand and China"],
    "03031":[M,r"\b2021\b",r"Total current assets[^\n]*19,815",r"Total current liabilities[^\n]*13,997"],
}


def freeze():
    check=study.read(prepare.OUT/"official-source-validation.json"); docs=study.read(prepare.OUT/"documents.json")
    by_name={d["id"]:d["gitBlob"] for d in docs};bank={}
    for q in check["rows"]:
        uid=q["id"];suffix=uid[-5:];original=sorted({e["pdfPage"] for e in q["evidence"]})
        source=q["originalDocument"];groups=[(source,original,"publisher")]
        groups.extend((alt["document"],alt["physicalPages"],"other reporting period")
                      for alt in q["confirmedAlternatePeriodProof"])
        if suffix=="02024":groups.append((source,[94],"sufficient original subset"))
        if suffix=="00288":groups.append((source,[3],"other same-file page"))
        alternatives=[]
        for name,physical,why in groups:
            blob=by_name[name];texts=pages(blob)
            clauses=[]
            for expr in CLAUSES[suffix]:
                matches=[[n-1,a.start(),a.end()] for n in physical for a in re.finditer(expr,texts[n-1],re.I)]
                if not matches:raise ValueError(f"Missing original witness {name} {physical}: {expr}")
                clauses.append(dict(expression=expr,positions=matches))
            alternatives.append(dict(kind=why,blob=blob,document=name,physicalPages=physical,clauses=clauses))
        bank[uid]=dict(assessment=q["originalReferenceAssessment"],groups=alternatives)
    study.write_once(OUT/"source-key.json",dict(code=study.filehash(Path(__file__)),sourceCheck=study.filehash(prepare.OUT/"official-source-validation.json"),
        rule="Keep the complete official address group, then allow separately confirmed same-file/other-year proofs. A stronger secondary endpoint requires one complete group and at least one fully exposed original interval for every listed literal clause in that group. Row labels are bound to operands on the same original line. Units, years and certain descriptive phrases use separately address-checked witnesses; lexical sufficiency is imperfect. In the Ulta fiscal-year and PayPal magnitude exceptions the clauses assess the as-filed source, not the erroneous or ambiguous reference.",questions=bank))
    return bank


def merge(spans):
    out=[]
    for a,b in sorted(spans):
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out


def score_kind(kind):
    docs=study.read(prepare.OUT/"documents.json"); bank=study.read(OUT/"source-key.json")["questions"]
    scores=defaultdict(dict); rows=[]
    for width in (190,425):
        receipt=study.read(prepare.OUT/f"{kind}-search-{width}.json")
        for uid,key in bank.items():
            path=prepare.TEMP/f"{kind}-rank-v2-{width}"/(uid+".json.gz")
            assert study.filehash(path)==receipt["receipts"][uid]
            pkt=json.loads(gzip.decompress(path.read_bytes()))
            for arm,view in pkt["views"].items():
                spans=defaultdict(list)
                for block in view["blocks"]:
                    for (i,pg),a,b in block:
                        blob=docs[i]["gitBlob"]
                        assert 0<=a<b<=len(pages(blob)[pg]);spans[blob,pg].append((a,b))
                spans={k:merge(v) for k,v in spans.items()}
                results=[]
                for g in key["groups"]:
                    pgmatch=all((g["blob"],pg-1) in spans for pg in g["physicalPages"])
                    literal=[any(lo<=a and b<=hi for pg,a,b in clause["positions"] for lo,hi in spans.get((g["blob"],pg),()))
                             for clause in g["clauses"]]
                    results.append(dict(kind=g["kind"],document=g["document"],pages=g["physicalPages"],allPages=pgmatch,
                                        literalClauses=literal,allWording=pgmatch and all(literal)))
                name=arm+str(width)
                row=dict(id=uid,arm=name,strict=results[0]["allPages"],plausible=any(v["allPages"] for v in results),
                         wording=any(v["allWording"] for v in results),sourceQA=key["assessment"],groups=results)
                scores[name][uid]=row;rows.append(row)
    summary={}
    for arm,rs in scores.items():
        assert len(rs)==12
        summary[arm]={metric:sum(r[metric] for r in rs.values()) for metric in ("strict","plausible","wording")}
        summary[arm]["valid10"]={metric:sum(r[metric] for r in rs.values() if r["sourceQA"]=="supported")
                                for metric in ("strict","plausible","wording")}
    study.write_once(OUT/(kind+".json"),dict(n=12,ownKey=study.filehash(OUT/"source-key.json"),summary=summary,rows=rows))
    body=["# Alternative original filing pages and operands · "+kind,
          "All twelve hash-reserved questions are retained. Strict requires every released evidence page. Plausible accepts separately verified complete source groups. Wording additionally requires each registered original operand/label or qualifier interval to lie entirely inside actual returned character ranges from one accepted group. Ten references were independently supported as worded; those cases are shown separately.",
          table(["Reader","Official pages / 12","Any verified group / 12","With literal evidence / 12","Supported 10, official / alternate / literal"],
                [[a,r["strict"],r["plausible"],r["wording"]," / ".join(str(v) for v in r["valid10"].values())] for a,r in summary.items()]),
          "The wording check can undercount paraphrases and proofs outside the independently identified pages, and separately visible qualifiers can still be misinterpreted. It is a source diagnostic, not a grade of financial correctness. [Fixed original source groups](source-key.json) · [All returned intervals assessed]("+kind+".json)"]
    (OUT/(kind+".md")).write_text("\n\n".join(body)+"\n")
    return summary


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser();cli.add_argument("mode",choices=["freeze","bm25","hybrid"]);args=cli.parse_args()
    if args.mode=="freeze":freeze()
    else:
        while any(not (prepare.OUT/f"{args.mode}-search-{w}.json").exists() for w in (190,425)):
            time.sleep(15)
        print(score_kind(args.mode))
