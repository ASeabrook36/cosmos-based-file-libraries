"""Keep the hosting document and request separate from the source-evidence annotations."""
import csv
import json
import zipfile
from collections import defaultdict

from demo.library_transfer.eval import study

HASHES={"privacy-test.tsv":"3822409246bfc733cdb17bb7bea85a92d906d76dae48763350c3306ee24a924a",
        "contract-nli-original.zip":"e03fc77bbf8b53e2976a250e81d8a294bc3d5e5fb014521e477dee9340d6287b"}


def source(data, domain, truth=False):
    name="privacy-test.tsv" if domain=="privacy" else "contract-nli-original.zip"
    p=data/name
    assert study.filehash(p)==HASHES[name]
    if domain=="contract":
        with zipfile.ZipFile(p) as z:
            dataset=json.loads(z.read("contract-nli/test.json"))
        for doc in dataset["documents"]:
            text=doc["text"]
            lines=text.splitlines(keepends=True)
            starts=[]; p0=0
            for line in lines:
                starts.append(p0);p0+=len(line)
            qs={k: v["hypothesis"] for k,v in dataset["labels"].items()}
            labels={}
            if truth:
                for k,v in doc["annotation_sets"][0]["annotations"].items():
                    xs=[tuple(doc["spans"][i]) for i in v["spans"]]
                    labels[k]=dict(primary=xs,any=xs,category=v["choice"])
            yield str(doc["id"]),[ln.rstrip("\r\n") for ln in lines],starts,qs,labels
        return
    files=defaultdict(dict); qs=defaultdict(dict); positives=defaultdict(lambda:defaultdict(lambda:[set(),set()]))
    with p.open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f,delimiter="\t"):
            d,k=r["DocID"],r["QueryID"]
            n=int(r["SentID"].rsplit("_",1)[-1])
            assert n not in files[d] or files[d][n]==r["Segment"]
            files[d][n]=r["Segment"]
            qs[d][k]=r["Query"]
            if truth:
                votes=[r[f"Ann{i}"] for i in range(1,7) if r[f"Ann{i}"] in {"Relevant","Irrelevant"}]
                yes=votes.count("Relevant")
                if votes and 2*yes>len(votes):positives[d][k][0].add(n)
                if yes:positives[d][k][1].add(n)
    for d,table in files.items():
        lines=[table[n] for n in range(len(table))];starts=[];off=0
        for ln in lines:
            starts.append(off);off+=len(ln)+1
        labs={}
        if truth:
            def spans(ids):
                return [(starts[i],starts[i]+len(lines[i])) for i in sorted(ids) if lines[i].strip()]
            labs={k:dict(primary=spans(positives[d][k][0]),any=spans(positives[d][k][1]),category="human question") for k in qs[d]}
        yield d,lines,starts,qs[d],labs
