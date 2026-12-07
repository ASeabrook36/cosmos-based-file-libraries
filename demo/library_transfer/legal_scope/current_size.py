"""Independently test the two actual repository chunk sizes on all fresh legal/privacy cases."""
import argparse
import gzip
import json
import tempfile
from collections import defaultdict
from functools import partial
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import numpy as np

from demo.library_transfer.current_baseline import engine
from demo.library_transfer.eval import study
from demo.library_transfer.legal_scope.evaluate import judge,merge
from demo.library_transfer.legal_scope.search import name
from demo.library_transfer.legal_scope.sources import HASHES,source
from demo.library_transfer.reader import DenseEncoder
from fli.chunking import Chunker,_SENTENCE_END

ARMS=("425","500")


def freeze(out):
    out.mkdir(exist_ok=True,parents=True)
    study.write_once(out/"lock.json",dict(source=HASHES,actualChunker=study.filehash(Path(engine.__file__)),
                    implementation=study.filehash(Path(__file__)),overlap=50,budget=900,
                    plan="Run both frozen repository sizes, both with adjacent passages, on all 2,491 fresh scoped questions. "
                    "Primary endpoint is mean full expert-evidence-unit recall per question with positive evidence, by domain. "
                    "The stricter exact boundary metric and sensitivity ignoring only removed closing quotes are separate. "
                    "Every charge is local. This does not evaluate model answers or general library discovery."))


def packets(data,out,cache):
    freeze(out)
    with tempfile.TemporaryDirectory() as tmp, DenseEncoder(cache) as encoder:
        corpus=Path(tmp)
        for domain in ("privacy","contract"):
            target=out/domain;target.mkdir(exist_ok=True)
            for doc,lines,starts,qs,_ in source(data,domain):
                dst=target/(name(doc)+".json.gz")
                if dst.exists():continue
                # One UTF-8 source line per original line/sentence, no artificial sections.
                path=corpus/"source.md"
                path.write_bytes("\n".join(lines).encode())
                rows={k:{} for k in qs};numbers={}
                for size in ARMS:
                    with patch.object(engine,"Chunker",partial(Chunker,target=int(size),overlap=50)):
                        heading,chunks,_,_=engine.locate_chunks(path,corpus)
                    idx=engine.NativeIndex(chunks,{path.name:heading},encoder)
                    numbers[size]=len(chunks)
                    try:
                        for k,q in qs.items():
                            packet=idx.packet(q,encoder.encode([q])[0],neighbor=True,budget=900)
                            ranges=[]
                            for s in packet["sources"]:
                                n=s["start_line"]-1;a=s["start_char"];b=s["end_char"]
                                assert s["end_line"]==n+1 and lines[n][a:b]==s["text"]
                                ranges.append([starts[n]+a,starts[n]+b])
                            rows[k][size]=dict(ranges=ranges,tokens=packet["tokens"])
                    finally:idx.hybrid.db.close()
                raw=gzip.compress(json.dumps(dict(phys=path.name,hash=study.filehash(path),rows=rows,chunkCount=numbers),separators=(",",":")).encode(),mtime=0)
                pending=dst.with_suffix(".pending");pending.write_bytes(raw);pending.replace(dst)
            print("Actual size",domain,"completed",len(list(target.glob("*.json.gz"))),"documents",flush=True)


def score(data,out):
    freeze(out)
    result={}
    for dom in ("privacy","contract"):
        rows=[];vectors=defaultdict(int)
        for doc,lines,starts,queries,labs in source(data,dom,truth=True):
            p=out/dom/(name(doc)+".json.gz")
            packed=json.loads(gzip.decompress(p.read_bytes()))
            assert packed["hash"]==study.qc.digest("\n".join(lines).encode()) and set(packed["rows"])==set(queries)
            text=[" "]*(starts[-1]+len(lines[-1]))
            # Only the quote characters actually removed by this chunker's sentence splitting are ignorable.
            clear=[]
            serialized="\n".join(lines)
            serialstart=[];pos=0
            for s,line in zip(starts,lines,strict=True):
                text[s:s+len(line)]=line;serialstart.append(pos);pos+=len(line)+1
            for m in _SENTENCE_END.finditer(serialized):
                for c in range(m.start(),m.end()):
                    if serialized[c] in {'"',"'"}:
                        import bisect
                        n=bisect.bisect_right(serialstart,c)-1
                        clear.append(starts[n]+c-serialstart[n])
            exact="".join(text)
            for x in clear:text[x]=" "
            adjusted="".join(text)
            for s,n in packed["chunkCount"].items():vectors[s]+=n
            for k,arms in packed["rows"].items():
                evidence=labs[k]["primary"]
                scored={}
                for setting,item in arms.items():
                    scored[setting]={}
                    for mode,body in (("strict",exact),("adjusted",adjusted)):
                        scored[setting][mode]=judge(merge(item["ranges"],body),evidence,body)
                rows.append(dict(doc=doc,id=k,arms=scored))
        assert len(rows)==(400 if dom=="privacy" else 2091)
        totals={}
        for mode in ("strict","adjusted"):
            applicable=[r for r in rows if r["arms"]["425"][mode]]
            by={}
            for s in ARMS:by[s]={k:mean(r["arms"][s][mode][k] for r in applicable) for k in ("any","all","recall")}
            grouped=defaultdict(list)
            for r in applicable:
                grouped[r["doc"]].append(r["arms"]["425"][mode]["recall"]-r["arms"]["500"][mode]["recall"])
            nums=np.array([sum(g) for g in grouped.values()]);sizes=np.array([len(g) for g in grouped.values()])
            rng=np.random.default_rng(42425);draw=rng.integers(len(sizes),size=(10000,len(sizes)))
            totals[mode]=dict(positive=len(applicable),bySize=by,intervalPP=(100*np.quantile(nums[draw].sum(1)/sizes[draw].sum(1),[.025,.975])).tolist())
        result[dom]=dict(n=len(rows),vectors=dict(vectors),sourceScores=totals,rows=rows)
    study.write_once(out/"results.json",result)
    for dom,v in result.items():print(dom,v["sourceScores"],flush=True)

if __name__=="__main__":
    c=argparse.ArgumentParser(description=__doc__)
    c.add_argument("step",choices=("packets","score"))
    for k in ("data","out","cache"):c.add_argument("--"+k,type=Path,required=True)
    a=c.parse_args()
    if a.step=="packets":packets(a.data,a.out,a.cache)
    else:score(a.data,a.out)
