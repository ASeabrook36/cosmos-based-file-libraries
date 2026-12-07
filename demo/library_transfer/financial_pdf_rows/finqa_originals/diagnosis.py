"""Summarize whether genuinely different row openings and adequate source keys existed."""
from collections import Counter
from statistics import median
import gzip,json
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare as filing
from demo.library_transfer.geometry.report import table
from . import prepare

def run():
    out=prepare.OUT;qs={r["id"]:r for r in study.read(out/"questions.json")};d=study.read(out/"bm25-results.json")
    docs=study.read(filing.OUT/"documents.json");seal=study.read(out/"bm25-search.json")["receipts"];all_vals={}
    for scope in ("issuer","filing","page"):
        g=[]
        for case,q in qs.items():
            ptr=seal[case];f=out/"bm25"/ptr["file"];assert study.filehash(f)==ptr["sha256"]
            packet=json.loads(gzip.decompress(f.read_bytes()))["scopes"][scope]
            tr=packet["trace"];prim=tr["printedYear"];ord=tr["issuerOnly"]
            ids=lambda t:[x["row"] for x in t["seeds"]]
            on_page=lambda t:any(docs[x["doc"]]["gitBlob"]==q["blob"] and x["page"]+1==q["physicalPage"] for x in t["seeds"])
            g.append(dict(active=bool(prim["seeds"]),chosenChanged=ids(prim)!=ids(ord),anyQualifying=bool(prim["withCertifiedYear"]),
                 printedOnSourcePage=on_page(prim),wordOnSourcePage=on_page(ord),rowLookupMS=packet["times"]["rowLookupMS"],yearSortMS=packet["times"]["sortMs"],
                 bothPackMS=packet["times"]["printedYearBothPackMs"]))
        all_vals[scope]={k:sum(x[k] for x in g) for k in ("active","chosenChanged","anyQualifying","printedOnSourcePage","wordOnSourcePage")}
        all_vals[scope].update({k:median(x[k] for x in g) for k in ("rowLookupMS","yearSortMS","bothPackMS")})
    reviews=[r for i in (1,2) for r in study.read(out/"source-audit"/f"review-{i}.json")];counts={k:dict(Counter(r[k] for r in reviews)) for k in ("published","mapped")}
    results=dict(cases=59,eightSourceReviews=counts,scopes=all_vals,pairedPrimary={a:d["contrasts"]["all/filing"][a]["completeJoint"] for a in
            ("flat190","near190","issuerOnly-headers","printedYear-nearby")},primarySource=study.filehash(out/"bm25-results.json"))
    study.write_once(out/"mechanism.json",results)
    delta=results["pairedPrimary"];alts=study.read(out/"acknowledged-alternate-pages"/"bm25.json")
    lines=["# What transferred to fresh financial-report questions",
       "In the 59-question active-filing test, the printed-year row reader recovered a complete set of expert program operands and marked support on 27 questions. Ordinary 190-token passages recovered 29, as did ordinary nearby passages and the same selected rows with equal-cost surrounding text. Supplying the source issuer but leaving competing filings in scope yielded 22 vs 19, and supplying the specific page yielded 47 vs 46. Source completeness does not establish a correct generated answer.",
       table(["Question context","Issued row openings","At least one certified candidate","Actual row choices changed by period","Row on marked page, year-ranked","Row on marked page, ordinary row index","Row lookup, median ms","Additional year sort, median ms"],
             [[sc,*[x[k] for k in ("active","anyQualifying","chosenChanged","printedOnSourcePage","wordOnSourcePage")],round(x["rowLookupMS"]),round(x["yearSortMS"],2)] for sc,x in all_vals.items()]),
       table(["Active-filing control","Year rank gains","Losses","Difference, pp","95% filing interval, pp"],[[a,z["wins"],z["losses"],z["differencePP"],z["clusterInterval"]] for a,z in delta.items()]),
       "Five of eight independently audited source references were usable on the mapped page. One was partially supported and two were unusable on that page. Three of eight coordinate mappings were complete, two partial, and three unmapped. One pagination error put an expert's amortization sentence on physical page 114 while the fingerprint seed identified page 115. Another expert program used worldwide pension contributions for a US-only question. Correct filing identity can coexist with a broken reference or a source-page boundary.",
       "The separately frozen neighboring-page sensitivity recovered "+str(alts["groups"]["all"]["scopes"]["filing"]["printedYear-headers"]["completeJoint"])+" vs "+str(alts["groups"]["all"]["scopes"]["filing"]["flat190"]["completeJoint"])+" joint evidence sets across all 59. Both preliminary development gains and this null primary transfer are relevant to deployment.",
       "[All source counts and costs](bm25.md) · [Independent source reviewer 1](source-audit/review-1.json) · [Independent source reviewer 2](source-audit/review-2.json) · [Alternate physical pages](acknowledged-alternate-pages/bm25.md)"]
    source_report=out/"bm25.md"
    source_report.write_text(source_report.read_text().replace("(../../demo/library_transfer/","(../../../demo/library_transfer/"))
    (out/"handoff.md").write_text("\n\n".join(lines)+"\n");print(results)
if __name__=="__main__":run()
