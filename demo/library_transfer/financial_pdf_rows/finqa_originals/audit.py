"""Show one original PDF and unconditioned expert question per issuer to two independent source reviewers."""
from collections import defaultdict
import hashlib
from pathlib import Path
import subprocess
from time import sleep
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare as filing,index as source
from . import prepare

def order(s):return hashlib.sha256(("fresh-source-financial-expert-evidence-v1/"+s).encode()).hexdigest()

def run():
    base=prepare.OUT;dest=base/"source-audit";imgs=dest/"pages";imgs.mkdir(parents=True,exist_ok=True)
    by=defaultdict(list)
    for q in study.read(base/"questions.json"):by[q["issuer"]].append(q)
    targets=sorted([min(gs,key=lambda q:order(q["id"])) for gs in by.values()],key=lambda q:order("reviewer/"+q["id"]))
    assert len(targets)==8
    study.write_once(dest/"reserved.json",dict(source=study.filehash(base/"selection.json"),targets=[q["id"] for q in targets],
                   selection="Minimum independently salted hash of untouched question identity per issuer, hash order split between two source reviewers."))
    while not (base/"source-keys.json").exists():sleep(5)
    gold=study.read(base/"source-keys.json");forms=[[],[]]
    for i,q in enumerate(targets):
        k=gold[q["id"]];blob=q["blob"];p=q["physicalPage"];img=imgs/(order(q["id"])[:12]+".png");pdf=filing.TEMP/"pdfs"/(blob+".pdf")
        assert filing.blob(pdf.read_bytes())==blob;src=source.pages(blob)[p-1]
        subprocess.run([filing.tool("pdftoppm"),"-f",str(p),"-l",str(p),"-png","-scale-to","1850","-singlefile",str(pdf),str(img.with_suffix(""))],check=True,capture_output=True)
        operands={}
        for arg,raw in k["accepted"]["byArg"].items():
            unique={tuple(tuple(z) for z in w["base"]+w["qualified"]):w for w in raw}
            items=[];seen=set()
            for w in unique.values():
                key=tuple(tuple(z) for z in w["qualified"] or w["base"])
                if key in seen:continue
                seen.add(key)
                items.append(dict(sourceYear=w["sourceYear"],dateQualified=bool(w["qualified"]),
                     spans=[dict(start=a,end=b,literal=src[a:b],surrounding=src[max(0,a-48):min(len(src),b+48)].strip()) for a,b in key]))
            operands[arg]=items
        forms[i%2].append(dict(id=q["id"],originalQuestion=q["question"],publisherAnswer=k["answer"],publisherProgram=k["program"],
            publisherSources=k["markedPublisherText"],ourOriginalOperandCandidates=operands,sourceFile=q["doc"],page=p,
            image=str(img.relative_to(dest)),imageSHA=study.filehash(img)))
    for i,items in enumerate(forms,1):study.write_once(dest/f"blind-{i}.json",dict(
       rubric="Use only this form and its separate original PDF images. Does the supplied original page substantiate the expert answer/program to the stated question? Classify published as usable, partial, or unusable. Separately rate mapped as complete, partial, or unmapped for whether the proposed original coordinates genuinely pin down the necessary numeric inputs with correct row, meaning and year when needed. If several candidates are offered, say if a misleading alternative could fool an evaluator; if none, say whether the values nevertheless exist in the image. Constants/past program results are exempt. Record {id,published,mapped,reason} per card. These are source audits; no reader output is shown.",
       cases=items))
    print("reserved and prepared",list(map(len,forms)),flush=True)
if __name__=="__main__":run()
