"""Check the exact already-reviewed operand rows in the 12-source development audit, without search packets."""
import json
import sqlite3
import re
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import index as filing,prepare
from . import index

SPEC={
    "03471":("2020",["Total current assets","Total current liabilities"]),
    "00288":("2023",["Cash and cash equivalents"]),
    "04700":("2016",["Total cost of revenue"]),
    "08286":("2019",["Net income"]),
    "00080":("2022",["Total current assets","Total current liabilities"]),
    "02024":("Health Care and Life",["2024"]),
    "00070":("2022",["Total current assets","Total current liabilities"]),
    "03031":("2021",["Total current assets","Total current liabilities"]),
}


def run():
    keys=study.read(prepare.OUT/"acknowledged-alternatives/source-key.json")["questions"]
    docs=study.read(prepare.OUT/"documents.json");by_name={d["id"]:i for i,d in enumerate(docs)}
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True);rows=[]
    for uid,q in keys.items():
        if uid[-5:] not in SPEC:continue
        kw,targets=SPEC[uid[-5:]];g=q["groups"][0];d=by_name[g["document"]];pages=filing.pages(g["blob"])
        for pattern in targets:
            clause=next(c for c in g["clauses"] if c["expression"].startswith(pattern))
            hits=[]
            for pg,a,b in clause["positions"]:
                for lo,hi,ctx in db.execute("select a,b,context from coords where doc=? and page=? and a<=? and b>=?",(d,pg,a,b)):
                    original=pages[pg];fields={k:original[x:y] for k,(_,x,y) in json.loads(ctx).items()}
                    hits.append(dict(originalPage=pg+1,rowRange=[lo,hi],inferred=fields,
                                     headerContainsExpectedLabel=kw.casefold() in fields.get("header","").casefold(),
                                     unitAttached=bool(fields.get("unit"))))
            rows.append(dict(id=uid,originalFile=g["document"],originalClause=clause["expression"],expectedHeader=kw,
                             exactRowDetected=bool(hits),expectedHeaderAppears=any(x["headerContainsExpectedLabel"] for x in hits),
                             unitAttached=any(x["unitAttached"] for x in hits),originals=hits))
    db.close();summary=dict(questions=len({r["id"] for r in rows}),operandRows=len(rows),
                            detected=sum(r["exactRowDetected"] for r in rows),
                            expectedHeader=sum(r["expectedHeaderAppears"] for r in rows),withUnit=sum(r["unitAttached"] for r in rows))
    study.write_once(index.OUT/"known-operand-extraction.json",dict(source=study.filehash(prepare.OUT/"acknowledged-alternatives/source-key.json"),
        index=study.filehash(index.OUT/"index.json"),scope="Eight of the twelve earlier source-audited questions contain directly checkable labeled numeric rows. Excluded from the 138 confirmation questions. This checks exact original line retention and expected year/benefit column wording when the physical target page is already identified. A matching year string alone does not verify alignment.",summary=summary,rows=rows))
    print(summary)


if __name__=="__main__":run()
