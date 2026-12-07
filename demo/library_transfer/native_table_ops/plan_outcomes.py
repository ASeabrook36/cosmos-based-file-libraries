"""Diagnostic only: compare the actual native chosen expressions before interpreting the final answers."""
from collections import Counter
from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.verified_table_ops.score import equivalent
from . import planning,prepare,service


def run():
    root=prepare.OUT;qs=planning.inventory()
    refs={r["id"]:r["answer"] for p in "AB" for r in study.read(root/p/"eval/answers.json")}
    previews=study.read(root/"previews.json");result=[]
    for choice in study.read(root/"native-plans.json"):
        uid=choice["id"];q=qs[uid];p=choice["expression"];t=planning.table(q)
        base=search.load(root/"ordinary"/(uid+".json.gz"))
        row=dict(id=uid,tier=choice["tier"],cohort=q["cohort"],panel=q["panel"],calculation=p is not None,result={})
        for label in ("full","visible160","visible900"):
            subset=None if label=="full" else {tuple(k) for k in base["views"][label[7:]]["visibleCells"]}
            if p is None:
                row["result"][label]=dict(answerAvailable=False,exact=False);continue
            s=service.TableServer(t,previews[uid]["columns"],subset)
            service.request(s,p);obj=s.last
            row["result"][label]=dict(answerAvailable=obj["answer"] is not None,exact=equivalent(obj["answer"],refs[uid]),scope=obj["certificate"])
        result.append(row)
    summary={}
    for n in ("both","luna","sol"):
        ss=[r for r in result if n=="both" or r["tier"]==n]
        summary[n]=dict(n=len(ss),invoke=sum(r["calculation"] for r in ss),
              conditions={l:dict(returned=sum(r["result"][l]["answerAvailable"] for r in ss),
                   officialMatch=sum(r["result"][l]["exact"] for r in ss)) for l in ("full","visible160","visible900")})
    study.write_once(root/"plan-execution-diagnostic.json",dict(rows=result,summary=summary,
                     note="Arithmetic outputs only, before the final answering models can use ordinary text, reject an inapt operation, or abstain. No final answer scores."))
    print(summary)


if __name__=="__main__":run()
