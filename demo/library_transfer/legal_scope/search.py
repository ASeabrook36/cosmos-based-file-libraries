"""Apply the locked meeting reader to scoped full contracts and policy sentences without answer annotations."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.legal_scope.sources import source,HASHES
from demo.library_transfer.meeting import reader
from demo.library_transfer.reader import DenseEncoder


def name(d):
    return hashlib.sha256(d.encode()).hexdigest()[:16]


def run(data,out,cache):
    here=Path(__file__).parent
    out.mkdir(exist_ok=True,parents=True)
    method=study.filehash(Path(reader.__file__))
    assert study.read(study.RECORDS/"meetings/lock.json")["methods"]["reader.py"]==method
    study.write_once(out/"design.json",dict(meetingReader=method,sourceSHA256=HASHES,
                     implementation={n:study.filehash(here/n) for n in ("search.py","sources.py","evaluate.py","protocol.md")}))
    with DenseEncoder(cache) as e:
        vectors={}
        for domain in ("privacy","contract"):
            target=out/domain
            target.mkdir(exist_ok=True)
            for doc,lines,starts,queries,truth in source(data,domain):
                assert not truth
                dest=target/(name(doc)+".json.gz")
                if dest.is_file():continue
                start=perf_counter()
                t=reader.Transcript([dict(speaker="",content=line) for line in lines],e)
                ingest=perf_counter()-start
                rows={}
                try:
                    for k,q in queries.items():
                        if q not in vectors:
                            tm=perf_counter()
                            vec=e.encode([q],cache=False)[0]
                            vectors[q]=(vec,1000*(perf_counter()-tm))
                        vec,embed=vectors[q]
                        scores={};cost={}
                        for s,h in t.indices.items():
                            tm=perf_counter();scores[s]=h.scores(q,vec);cost[s]=1000*(perf_counter()-tm)
                        arms={}
                        for a in reader.ARMS:
                            v=t.packet(q,vec,scores,a)
                            s=425 if a=="wideNearby" else 190 if a in ("flat","nearby") else 110
                            arms[a]=dict(spans=[[starts[i]+x,starts[i]+y] for i,x,y in v["source"]],
                                         tokens=v["tokens"],retrievalMs=embed+cost[s]+v["assemblyMs"])
                        rows[k]=arms
                    result=dict(document=doc,ingestSeconds=ingest,queries=len(queries),sourceLines=len(lines),
                                sourceDigest=study.qc.digest(study.qc.encode(lines).encode()),
                                passageVectors={s:len(h.vectors) for s,h in t.indices.items()},rows=rows)
                    raw=gzip.compress(json.dumps(result,separators=(",",":")).encode(),mtime=0)
                    pending=dest.with_suffix(".pending");pending.write_bytes(raw);pending.replace(dest)
                finally:t.close()
            print(domain,"sealed",len(list(target.glob("*.json.gz"))),"documents",flush=True)

if __name__=="__main__":
    c=argparse.ArgumentParser(description=__doc__)
    for s in ("data","out","cache"):c.add_argument("--"+s,type=Path,required=True)
    a=c.parse_args();run(a.data,a.out,a.cache)
