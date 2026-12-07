"""Freeze a balanced source-only sample of issued automatic plans before evaluating the answers."""
import time
from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from . import operation, select


def run():
    out=select.OUT
    while not all((out/p/"openings/complete.json").exists() for p in "AB"):
        time.sleep(2)
    omitted={r["id"] for i in (1,2) for r in study.read(out/"blind-plans"/f"reviewer-{i}.json")}
    forms={1:[],2:[]}
    for p in "AB":
        eligible=[]
        for r in study.read(out/p/"questions.json"):
            if r["id"] in omitted:continue
            x=search.load(out/p/"openings"/(r["id"]+".json.gz"))["programs"]["automatic"]["expression"]
            if x is not None:eligible.append((r,x))
        eligible.sort(key=lambda ix:select.order("intent-audit/"+p,ix[0]["id"]))
        for i,(r,x) in enumerate(eligible[:6]):
            t=operation.Table.read(out/p/"tables"/(r["document"]+".tsv"))
            forms[1+i%2].append(dict(id=r["id"],question=r["question"],page=r["title"],columns=t.head,
                                      firstThree=t.rows[:3],proposedExpression=x))
    for i,rows in forms.items():study.write_once(out/"intent-audit"/f"form-{i}.json",rows)
    print("Independent six-plan forms ready")


if __name__=="__main__":run()
