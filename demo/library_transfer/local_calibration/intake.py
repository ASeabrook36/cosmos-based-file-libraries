"""Build weakly supervised reader choices using only original sources and an offline question generator."""
import argparse
import hashlib
import json
import subprocess
import time
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.legal_scope.sources import source
from demo.library_transfer.meeting.fetch import REV
from demo.library_transfer.meeting.reader import ARMS, Transcript
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import slices,tokens

ORDER=("flat","nearby","wideNearby","diverse","regularParents","topicParents")


def files(data):
    for domain in ("privacy","contract"):
        for doc,lines,_,_,_ in source(data,domain):
            yield domain,doc,[{"speaker":"","content":s} for s in lines]
    manifest=study.read(data/"qmsum/manifest.json")
    assert manifest["revision"]==REV
    for spec in manifest["files"]:
        p=data/"qmsum"/spec["path"]
        assert study.filehash(p)==spec["sha256"]
        yield "meeting",spec["path"],study.read(p)["meeting_transcripts"]


def samples(domain,doc,turns):
    available=[]
    for i,turn in enumerate(turns):
        text=turn["content"]
        for a,b in slices(text):
            sub=text[a:b].strip()
            if 12<=tokens(sub)<=100 and len(sub.split())>=7:
                j=a+text[a:b].find(sub)
                noise=hashlib.sha256((domain+"/"+doc+"/"+str(i)+"/"+str(j)).encode()).hexdigest()
                available.append((noise,i,j,j+len(sub),sub))
    selected=[]
    count=min(8,len(available))
    for n in range(count):
        group=available[n*len(available)//count:(n+1)*len(available)//count]
        _,i,a,b,sub=min(group,key=lambda z:z[0])
        k=study.qc.digest(f"{domain}/{doc}/{i}/{a}/{b}".encode())[:20]
        selected.append(dict(id=k,domain=domain,document=doc,turn=i,a=a,b=b,indexText=sub))
    return selected


def covered(probe,spans,text):
    needed=probe["a"]
    for a,b in sorted((a,b) for i,a,b in spans if i==probe["turn"]):
        if b<=needed:continue
        if a>=probe["b"] or text[needed:a].strip():break
        needed=max(needed,b)
        if needed>=probe["b"]:return True
    return not text[needed:probe["b"]].strip()


def main():
    c=argparse.ArgumentParser(description=__doc__)
    for s in ("data","out"):c.add_argument("--"+s,type=Path,required=True)
    a=c.parse_args();out=a.out;data=a.data;out.mkdir(exist_ok=True,parents=True)
    here=Path(__file__).parent
    qgen=study.TRIAL/"local_catalogue/worker.py"
    lock=dict(priorMeetingReader=study.read(study.RECORDS/"meetings/lock.json")["methods"]["reader.py"],
              code={n:study.filehash(here/n) for n in ("protocol.md","intake.py","outcomes.py")},
              generator=study.filehash(qgen),generatorModel=study.read(data/"local-qgen-model/receipt.json"))
    study.write_once(out/"lock.json",lock)
    probes=[r for domain,doc,turns in files(data) for r in samples(domain,doc,turns)]
    study.write_once(out/"probes.json",probes)
    generated=out/"queries.json"
    if not generated.exists():
        subprocess.run([str(data/"local-qgen-env/bin/python"),str(qgen),str(data/"local-qgen-model"),str(out/"probes.json"),str(generated)],check=True)
    questions={r["id"]:r["queries"] for r in study.read(generated)["items"]}
    assert set(questions)=={r["id"] for r in probes}
    with DenseEncoder(data/"legal-vectors.sqlite") as encoder:
        for domain,doc,turns in files(data):
            path=out/domain/(study.qc.digest(doc.encode())[:16]+".json")
            if path.exists():continue
            target=[r for r in probes if r["domain"]==domain and r["document"]==doc]
            t0=time.monotonic();t=Transcript(turns,encoder);measurements=[]
            try:
                for p in target:
                    for q in questions[p["id"]]:
                        if not q.strip():continue
                        vec=encoder.encode([q])[0]
                        weights={size:ix.scores(q,vec) for size,ix in t.indices.items()}
                        one={}
                        for method in ARMS:
                            reply=t.packet(q,vec,weights,method)
                            one[method]=covered(p,reply["source"],turns[p["turn"]]["content"])
                        measurements.append(dict(probe=p["id"],query=q,success=one))
            finally:t.close()
            totals={m:sum(r["success"][m] for r in measurements) for m in ORDER}
            best=max(ORDER,key=totals.get)
            if totals[best]<totals["flat"]+2:best="flat"
            study.write_once(path,dict(domain=domain,document=doc,selected=best,probes=measurements,totals=totals,
                                  localSeconds=time.monotonic()-t0,sourceDigest=study.qc.digest(study.qc.encode(turns).encode())))
    print("All 166 source-only choices closed",flush=True)

if __name__=="__main__":main()
