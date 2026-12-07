"""Charge cumulative model-visible evidence and seal the ordinary cells accessible at each cap."""
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid,tokens
from demo.library_transfer.verified_table_ops import packets
from . import planning,prepare,service


def render(t,doc,order,cap,prefix=""):
    src=Source(t.literal); anchors=src.windows(190,19)
    pkt=Packet(src,doc,cap)
    if prefix:pkt.parts=[prefix];pkt.used=tokens(prefix)
    for j in order:
        if cap-pkt.used<15:break
        n=anchors[j]
        if not pkt.full(n,n):pkt.crop(n,n)
    text="\n\n".join(pkt.parts)
    assert tokens(text)==pkt.used<=cap
    return dict(text=text,tokens=pkt.used,spans=[list(s) for s in pkt.spans],sha256=prepare.old.history.select.digest(text))


def freeze_ranks():
    root=prepare.OUT;dest=root/"ordinary";dest.mkdir(exist_ok=True);md={}
    previews=study.read(root/"previews.json")
    with DenseEncoder(prepare.old.history.select.DATA/"wtq-native-tables.sqlite") as enc:
        for uid,q in planning.inventory().items():
            path=dest/(uid+".json.gz")
            if path.exists():md[uid]=study.filehash(path);continue
            t=planning.table(q);src=Source(t.literal);ns=src.windows(190,19)
            ix=Hybrid([q["title"]+"\n"+t.literal[v.lo:v.hi] for v in ns],enc)
            try:
                started=perf_counter();v=enc.encode([q["question"]],cache=False)[0];scores=ix.scores(q["question"],v)
                flat=np.argsort(-scores,kind="stable").tolist();rank=[]
                for i in flat:
                    rank.append(i);possible=[k for k in (i-1,i+1) if 0<=k<len(ns)]
                    if possible:rank.append(max(possible,key=lambda k:scores[k]))
                order=list(dict.fromkeys(rank));elapsed=(perf_counter()-started)*1000
            finally:ix.db.close()
            out={};prev=previews[uid]
            for cap in (160,900):
                started=perf_counter();box=render(t,q["document"],order,cap,prev["text"])
                visible=packets.complete_cells(t.spans,box["spans"])|{tuple(k) for k in prev["cells"]}
                box["visibleCells"]=[list(c) for c in sorted(visible)]
                box["retrievalMs"]=elapsed+(perf_counter()-started)*1000
                out[str(cap)]=box
            search.store(path,dict(id=uid,source=t.sha,rank=order,views=out,rankMs=elapsed))
            md[uid]=study.filehash(path)
    study.write_once(root/"ordinary-lock.json",dict(packets=md,source=study.filehash(Path(__file__)),
                     implementation=study.filehash(Path(service.__file__)),selection=study.filehash(root/"selection-lock.json")))


def action_views(q,tier,choice):
    uid=q["id"];root=prepare.OUT;t=planning.table(q);prev=study.read(root/"previews.json")[uid]
    basis=search.load(root/"ordinary"/(uid+".json.gz"));assert basis["source"]==t.sha
    output={}
    for cap in (160,900):
        prior=tokens(prev["text"]); ordinary=basis["views"][str(cap)]
        out={"ordinary":{"source":ordinary,"planSourceTokens":0,"tableCalls":0,"serviceMs":0}}
        for arm in ("full","visible"):
            subset=({tuple(k) for k in ordinary["visibleCells"]} if arm=="visible" else None)
            start=perf_counter();expr=choice["expression"]
            if expr is None:
                prefix="";result=None;counter=0
            else:
                srv=service.TableServer(t,prev["columns"],subset,cap-prior)
                prefix=service.request(srv,expr);result=srv.last;counter=1
                if "receipt" in result:
                    handle=result["receiptSHA256"][:16]
                    replay=srv.call("open_calculation_receipt",{"receipt":handle})
                    assert replay["source"]==t.sha and replay["cells"]==result["receipt"]["inputCells"][:25]
            ms=(perf_counter()-start)*1000
            # The final native session receives newly returned data only. Prior preview remains charged once.
            start=perf_counter();box=render(t,q["document"],basis["rank"],cap-prior,prefix)
            box["retrievalMs"]=basis["rankMs"]+(perf_counter()-start)*1000
            assert box["tokens"]+prior<=cap
            out[arm]=dict(source=box,planSourceTokens=prior,tableCalls=counter,serviceMs=ms,toolText=prefix,result=result)
        output[str(cap)]=out
    return output


if __name__=="__main__":freeze_ranks()
