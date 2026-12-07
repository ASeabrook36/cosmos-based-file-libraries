"""Unmask independent partial-evidence judgments after both reviews have sealed."""
from collections import Counter
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from .answerability_audit import OUT

def run():
    seal=study.read(OUT/"selection.json")
    side={r["id"]:r for r in seal["key"]}
    rows=[]
    for i in (1,2):
        form={r["id"]:r for r in study.read(OUT/f"blind-{i}.json")["cards"]}
        reviews=study.read(OUT/f"review-{i}.json")
        assert len(reviews)==len(form) and {r["id"] for r in reviews}==set(form)
        for review in reviews:
            k=side[review["id"]];assert k["reviewer"]==i
            other="nearby" if k["first"]=="headers" else "headers"
            row=dict(k,question=form[review["id"]]["question"],source=form[review["id"]]["sourceFile"],
                     page=form[review["id"]]["physicalPage"],operand=review["operand"],reason=review["reason"])
            row[k["first"]]=review["first"];row[other]=review["second"];rows.append(row)
    def summarize(group):
        return dict(sample=len(group),operands=dict(Counter(r["operand"] for r in group)),
               results={arm:dict(levels=dict(Counter(r[arm]["level"] for r in group)),
                    periodEstablished=sum(r[arm]["period"]=="established" for r in group),
                    unitsEstablished=sum(r[arm]["units"]=="established" for r in group)) for arm in ("headers","nearby")})
    groups={s:summarize([r for r in rows if r["stratum"]==s]) for s in seal["sample"]};overall=summarize(rows)
    result=dict(design=study.filehash(OUT/"design-lock.json"),inputs=[study.filehash(OUT/f"review-{i}.json") for i in (1,2)],
                fullUnfilteredPopulation=138,inactive=seal["inactive"],populations=seal["populations"],sample=groups,
                overall=overall,cases=rows)
    study.write_once(OUT/"blind-results.json",result)
    lines=["# Can the opened printed row support the question?",
          "Two independent reviewers read 12 different questions each. Each saw the requested fact, the selected row with its actual issuer and page, and both source excerpts in masked order. The 24 questions deliberately include eight of the ten where a selected row landed on a publisher-marked page. They are an enriched diagnostic sample.",
          table(["Study stratum","Eligible / 138","Reviewed","Real operand","Uncertain","Usable operand or complete, printed headers","Usable operand or complete, nearby","Complete, headers / nearby"],
              [[k,pop,n["sample"],n["operands"].get("yes",0),n["operands"].get("uncertain",0),
                *[sum(n["results"][arm]["levels"].get(l,0) for l in ("operand","complete")) for arm in ("headers","nearby")],
                " / ".join(str(n["results"][arm]["levels"].get("complete",0)) for arm in ("headers","nearby"))]
               for k,pop,n in [(k,seal["populations"][k],v) for k,v in groups.items()]+[("All reviewed",137,overall)]]),
           "At least one selected row returned in 137/138. The two methods necessarily share each inspected page identity. Differences here measure whether the reader puts enough period, unit, label and value information into the same source allowance. One judgement per card; this is a source-reading audit, not an end-to-end answer trial.",
           table(["Real or plausible operand","Source page","With headers","With nearby text","Independent source reading"],
               [[r["question"],r["source"]+" p. "+str(r["page"]),r["headers"]["level"],r["nearby"]["level"],r["reason"]] for r in rows if r["operand"]!="no"]),
           "[Every masked decision and study stratum](blind-results.json) · [Original PDF verification](../source-audit/review.json)"]
    (OUT/"blind-results.md").write_text("\n\n".join(lines)+"\n");print(groups,overall)
if __name__=="__main__":run()
