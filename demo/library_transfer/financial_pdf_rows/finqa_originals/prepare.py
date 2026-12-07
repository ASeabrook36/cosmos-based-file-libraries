"""Freeze neutral questions, same-scope identities and the mappings to original report pages."""
from collections import Counter
import hashlib
from pathlib import Path
from demo.library_transfer.eval import study
from demo.library_transfer.financial_pdf_rows.scoped import finqa_feasibility as prior
from demo.library_transfer.financial_pdf_rows.scoped import scan

OUT=study.RECORDS/"finqa-original-pdfs"
HERE=Path(__file__).parent

def run():
    OUT.mkdir(exist_ok=True)
    src=scan.OUT/"finqa-validated-matches.json";accepted=study.read(src)["accepted"]
    byid={r["id"]:r for part in ("dev","test") for r in study.read(prior.ARCHIVE/f"finqa-{part}.json")}
    counts=Counter();panels={};totals=Counter()
    for r in accepted:counts[r["match"]["issuer"]]+=len(r["questions"])
    for issuer in sorted(counts,key=lambda i:(-counts[i],i)):
        panel=min(("A","B"),key=lambda p:(totals[p],p));panels[issuer]=panel;totals[panel]+=counts[issuer]
    rows=[]
    for r in accepted:
        for uid,part in r["questions"].items():
            original=byid[uid]; asserted=r["match"]
            assert original["filename"]==r["finQAPage"]
            rows.append(dict(id=uid,sourcePage=r["finQAPage"],part=part,question=original["qa"]["question"],
                blob=asserted["blob"],physicalPage=asserted["physicalPage"],doc=asserted["document"],
                issuer=asserted["issuer"],panel=panels[asserted["issuer"]]))
    rows.sort(key=lambda r:hashlib.sha256(("fresh-filing-questions-v1/"+r["id"]).encode()).hexdigest())
    assert len(rows)==len({r["id"] for r in rows})==59
    study.write_once(OUT/"questions.json",rows)
    study.write_once(OUT/"selection.json",dict(input=study.filehash(src),protocol=study.filehash(HERE/"protocol.md"),code=study.filehash(Path(__file__)),
        questions=study.filehash(OUT/"questions.json"),n=len(rows),panels=dict(totals),acceptedPages=len(accepted),reports=len({r["blob"] for r in rows}),
        issuers=dict(counts),historicalFinQAExcluded=114,scope="Independent natural FinQA questions. The original task showed a source page. The active-whole-filing primary and issuer settings must recover evidence from a larger original source."))
    print(dict(totals),flush=True)

if __name__=="__main__":run()
