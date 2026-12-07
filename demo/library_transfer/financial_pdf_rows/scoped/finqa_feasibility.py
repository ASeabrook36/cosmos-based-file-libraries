"""Find untouched FinQA source pages reprinted in the 368 original PDFs, without opening answer fields."""
from collections import defaultdict
import hashlib
import html
import re
from pathlib import Path
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare,index as filing
from .scan import OUT

ARCHIVE=Path("/private/tmp/library-public-bench")
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def words(s):
    s=html.unescape(re.sub("<[^>]*>","",s));s=re.sub(r"(?<=\d),(?=\d{3}\b)","",s)
    return re.findall(r"[a-z0-9]+",s.casefold())

def run():
    records=study.RECORDS
    excluded={v for part in ("dev","test") for v in study.read(records/"report-tables"/part/"design.json")["reportHashes"]}
    excluded|={digest(v["group"]) for v in study.read(records/"capability-library-files/selection.json")["sources"].values() if v["genre"]=="financial"}
    docs=study.read(prepare.OUT/"documents.json");fy={d["fileYear"] for d in docs if d["kind"]=="10k"};seen={};qs=defaultdict(dict)
    for part in ("dev","test"):
        for row in study.read(ARCHIVE/("finqa-"+part+".json")):
            filename=row["filename"];group=filename.rsplit("/",1)[0];_,year,*_=filename.split("/")
            if year not in fy or digest(group) in excluded:continue
            seen.setdefault(filename,(year,row["pre_text"]+row["post_text"],row["table_ori"]))
            qs[filename][row["id"]]=part
    postings=defaultdict(lambda:defaultdict(list))
    for name,(year,prose,grid) in seen.items():
        for kind,lines in (("prose",prose),("table",[" ".join(map(str,r)) for r in grid])):
            for n,line in enumerate(lines):
                ws=words(line)
                for i in range(max(0,len(ws)-6)):
                    anchor=tuple(ws[i:i+7])
                    if len(set(anchor))>=4:postings[year][anchor].append((name,kind,n))
    matches=defaultdict(list);checked=set()
    for d in docs:
        year=d["fileYear"];blob=d["gitBlob"]
        if d["kind"]!="10k" or blob in checked or not postings[year]:continue
        checked.add(blob);targets=postings[year]
        for pg,src in enumerate(filing.pages(blob)):
            w=words(src);hit=defaultdict(lambda:{"prose":set(),"table":set(),"anchors":set()})
            for i in range(max(0,len(w)-6)):
                a=tuple(w[i:i+7])
                for name,kind,n in targets.get(a,()):
                    hit[name][kind].add(n);hit[name]["anchors"].add(a)
            for name,v in hit.items():
                if len(v["anchors"])>=10 and len(v["prose"])+len(v["table"])>=3 and (len(v["table"])>=1 or len(v["prose"])>=6):
                    matches[name].append(dict(blob=blob,physicalPage=pg+1,document=d["id"],issuer=d["company"],anchors=len(v["anchors"]),
                               proseLines=len(v["prose"]),tableRows=len(v["table"])))
    accepted=[]
    for name,mp in matches.items():
        v=sorted(mp,key=lambda x:(-x["anchors"],-x["tableRows"],-x["proseLines"]))
        # Require a substantially stronger match than any competing original page.
        if len(v)==1 or v[0]["anchors"]>=3*v[1]["anchors"]:
            accepted.append(dict(finQAPage=name,match=v[0],competitors=v[1:],questions=qs[name]))
    out=dict(publicInputs={part:study.filehash(ARCHIVE/f"finqa-{part}.json") for part in ("dev","test")},officialFiles=len(docs),
        excludedPriorReportHashes=len(excluded),candidatePublicPages=len(seen),candidateQuestions=sum(map(len,qs.values())),
        eligibleOriginalBlobs=len(checked),uniquelyMatchedSourcePages=len(accepted),
        matchedQuestions=sum(len(v["questions"]) for v in accepted),distinctMatchedReports=len({v["match"]["blob"] for v in accepted}),
        touchedFields=["id","filename","table_ori","pre_text","post_text"],matches=accepted)
    study.write_once(OUT/"finqa-fingerprint-feasibility.json",out)
    print({k:v for k,v in out.items() if k not in ("matches","publicInputs")},flush=True)
if __name__=="__main__":run()
