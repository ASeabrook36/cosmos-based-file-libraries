"""Summarize blinded original-page year and unit checks and preserve all unresolved activations."""
from collections import Counter
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from .scan import OUT

def run():
    folder=OUT/"value-audit";all_rows=[]
    for i in (1,2):
        src={r["id"]:r for r in study.read(folder/f"blind-{i}.json")["cases"]};grades=study.read(folder/f"review-{i}.json")
        assert {r["id"] for r in grades}==set(src) and len(grades)==len(src)
        for r in grades:
            assert r["row"] in ("yes","no","uncertain") and r["year"] in ("yes","no","uncertain") and r["unit"] in ("yes","no","uncertain","absent")
            all_rows.append(dict(r,source=src[r["id"]]["source"],page=src[r["id"]]["page"],value=src[r["id"]]["proposedValue"],
                                 intendedYear=src[r["id"]]["proposedYear"],unitShown=src[r["id"]]["proposedUnit"]))
    raw=study.read(folder/"bm25-physical-replay.json")
    all_by_id={r["id"]:r for r in raw["physicalValues"]};lookup={r["id"]:r for r in all_rows}
    counts={k:dict(Counter(v[k] for v in all_rows)) for k in ("row","year","unit")}
    activations={}
    for method in ("issuerOnly","filingYear","printedYear"):
        ids=[r["id"] for r in raw["activated"] if r["locator"]==method];reviewed=[lookup[i] for i in ids if i in lookup]
        activations[method]=dict(n=len(ids),secondPhysicalYearCheck=raw["byLocator"][method]["year"],reportedUnitFlags=raw["byLocator"][method]["units"],
            imageReviewedActivations=len(reviewed),imageUnassessedActivations=len(ids)-len(reviewed),imageYear=dict(Counter(x["year"] for x in reviewed)),
            imageUnit=dict(Counter(x["unit"] for x in reviewed)))
    r=dict(images=len(all_rows),counts=counts,sourceValues=all_rows,activations=activations,scope="Distinct PDF file per sampled unit; oversamples offered units. All uncoded semantic identities and units are unknown.")
    study.write_once(folder/"independent-audit.json",r)
    lines=["# Did the activated values really sit under those dates and units?",
      f"Two independent reviewers inspected {len(all_rows)} distinct original files in a source-only sample of actual printed-year row activations. The sample deliberately includes units when they were offered. Each recorded judgment has the original file, physical page, amount and proposed period.",
      table(["Physical property","Supported","Incorrect","Uncertain","Absent"],[[k,*[v.get(x,0) for x in ("yes","no","uncertain","absent")]] for k,v in counts.items()]),
      table(["Ranking","Total activated requested-period values","Unique activated values","Word-box replay supports that year","Word-box replay finds another closest year","Unresolved by word boxes","Activations covered by the reviewed examples"],
        [[k,x["n"],raw["byLocator"][k]["unique"],x["secondPhysicalYearCheck"].get("same printed year supported by word boxes",0),
          x["secondPhysicalYearCheck"].get("different year is physically closest",0),
          sum(v for m,v in x["secondPhysicalYearCheck"].items() if m not in ("same printed year supported by word boxes","different year is physically closest")),
          x["imageReviewedActivations"]] for k,x in activations.items()]),
      "The second physical representation verifies original word bounding boxes through the same PDF rendering library. Agreement confirms geometric alignment only. The independent images establish actual period and unit semantics only for selected examples. Every other semantic unit remains unreviewed.",
      "[All independent judgments](independent-audit.json) · [All activated values, source spans and unresolved flags](bm25-physical-replay.json)"]
    (folder/"independent-audit.md").write_text("\n\n".join(lines)+"\n");print(counts,flush=True)
if __name__=="__main__":run()
