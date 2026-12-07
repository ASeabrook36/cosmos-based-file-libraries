"""Open matching printed rows from identical search seeds and source-token-matched surroundings."""
import argparse
import gzip
import json
import sqlite3
from pathlib import Path
from time import perf_counter,sleep

import numpy as np
from demo.library_transfer.claim_evidence.reader import Packet,Span
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare,search as baseline
from demo.library_transfer.reader.engine import terms,tokens
from . import index

GENERIC={"total","net","year","years","fiscal","quarter","financial","balance","statement","statements","reported","data",
         "million","millions","usd","billion","billions","answer","company","amount","period","round","decimal","places"}


def content_words(s):
    return {w.removesuffix("s") for w in terms(s) if len(w)>2 and w.isalpha() and w not in GENERIC}


def get_row(raw):
    uid,d,p,a,b,n,label,ctx=raw
    return dict(id=uid,d=d,p=p,a=a,b=b,line=n,label=label,ctx=json.loads(ctx))


def eligibility(r,qwords):
    if not ({"header","unit"} & set(r["ctx"])):
        return 0
    return len(content_words(r["label"])&qwords)


def seed_rows(db,reader,order,q):
    wanted=content_words(q);found=[];seen=set()
    for position,j in enumerate(order[:24],1):
        d,p,a,b=map(int,reader.coords[j])
        if (d,p) in seen:continue
        records=[get_row(r) for r in db.execute("select * from coords where doc=? and page=? and a<? and b>? order by line",
                                                (d,p,b,a))]
        candidates=[(eligibility(r,wanted),r) for r in records]
        candidates=sorted(((s,r) for s,r in candidates if s),key=lambda v:(-v[0],v[1]["line"]))
        if candidates:
            row=candidates[0][1];row["rank"]=position;found.append(row);seen.add((d,p))
    return found


def global_rows(db,q):
    wanted=content_words(q);words=terms(q)
    if not words:return []
    query=" OR ".join('"'+v.replace('"','""')+'"' for v in words[:55])
    rows=db.execute("select c.* from item join coords c on c.id=item.rowid where item match ? order by rank limit 120",(query,))
    seen=set();found=[]
    for position,raw in enumerate(rows,1):
        r=get_row(raw);address=r["d"],r["p"]
        if address not in seen and eligibility(r,wanted):
            r["rank"]=position;found.append(r);seen.add(address)
    return found


def cost(pkt,spans):
    return tokens("\n\n".join(pkt.parts+[pkt.render(spans)]))


def neighborhood(pkt,addr,a,b,target):
    """Keep the whole seed row and match cumulative citation/source charge exactly."""
    src=pkt.pages[addr]["text"];max_extra=len(src)-(b-a)
    for side in (.5,1,0):
        def spans(n):
            left=min(a,round(n*side));right=min(len(src)-b,n-left)
            left=min(a,n-right)
            return [Span(addr,a-left,b+right)]
        lo,hi=0,min(max_extra,3700)
        while lo<=hi:
            m=(lo+hi)//2;s=spans(m);used=cost(pkt,s)
            if used==target:return s
            if used<target:lo=m+1
            else:hi=m-1
        for n in range(max(0,hi-6),min(max_extra,lo+6)+1):
            s=spans(n)
            if cost(pkt,s)==target:return s
    return None


def paired(reader,order,rows,base_view):
    packs=[Packet(reader.page_view),Packet(reader.page_view)];used=[];unmatched=0
    for r in rows:
        if len(used)==3:break
        addr=r["d"],r["p"]
        row=Span(addr,r["a"],r["b"])
        context=[]
        for kind in ("header","unit","title"):
            if kind not in r["ctx"]:continue
            _,a,b=r["ctx"][kind]
            if (a,b) not in context:context.append((a,b))
        for count in range(len(context),0,-1):
            sr=[Span(addr,a,b) for a,b in sorted(context[:count])]+[row]
            charge=cost(packs[0],sr)
            if charge-packs[0].used>120 or charge>360:continue
            ns=neighborhood(packs[1],addr,row.start,row.end,charge)
            if ns is None:
                unmatched+=1;continue
            assert packs[0].add(sr,charge) and packs[1].add(ns,charge) and packs[0].used==packs[1].used==charge
            used.append(dict(row=r["id"],doc=r["d"],page=r["p"],rank=r["rank"],line=r["line"],contexts=context[:count],
                             sourcePrefixTokens=charge,matchedRange=[ns[0].start,ns[0].end]))
            break
    if not used:
        return [dict(tokens=base_view["tokens"],blocks=base_view["blocks"]) for _ in packs],used,unmatched
    views=[]
    for pk in packs:
        for j in order[:baseline.DEPTH]:
            d,p,a,b=map(int,reader.coords[j])
            pk.add([Span((d,p),a,b)],baseline.CAP,trim=True)
            if pk.used>=baseline.CAP-2:break
        views.append(dict(tokens=pk.used,blocks=pk.blocks))
    return views,used,unmatched


def freeze():
    study.write_once(index.OUT/"reader-lock.json",dict(selection=study.filehash(index.OUT/"selection-lock.json"),
            code=study.filehash(Path(__file__)),physical=study.filehash(Path(index.physical.__file__)),
            baseline=study.filehash(Path(baseline.__file__)),baselineCoordinateOrder="immutable prior ordinary full-library 190-token ranking",
            sourceProof="Same three actual seed rows and exactly matched cumulative source plus citation cost before filling with original ordinary passages."))


def run(kind):
    freeze()
    while not (index.OUT/"index.json").exists() or any(not(prepare.OUT/f"{kind}-search-{w}.json").exists() for w in (190,425)):
        sleep(15)
    seal=study.read(prepare.OUT/f"{kind}-search-190.json")
    assert study.filehash(index.DB)==study.read(index.OUT/"index.json")["sha256"]
    db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True)
    reader=baseline.Search(190,True)
    receipts={};qs=study.read(index.OUT/"questions.json"); dest=index.OUT/kind;dest.mkdir(exist_ok=True)
    for q in qs:
        uid=q["id"];f=dest/(uid+".json.gz")
        if not f.exists():
            folder=prepare.TEMP/f"{kind}-rank-v2-190"; original=folder/(uid+".json.gz")
            assert study.filehash(original)==seal["receipts"][uid]
            prior=json.loads(gzip.decompress(original.read_bytes()))
            order=np.load(folder/(uid+".npy"),allow_pickle=False)
            flat=prior["views"]["flat"]; recreated=reader.pack(order,None,False)
            assert json.loads(json.dumps(recreated))=={"tokens":flat["tokens"],"blocks":flat["blocks"]}
            results={}
            for strategy in ("seed","global"):
                start=perf_counter();rows=seed_rows(db,reader,order,q["question"]) if strategy=="seed" else global_rows(db,q["question"])
                lookup_ms=(perf_counter()-start)*1000;start=perf_counter()
                views,used,unmatched=paired(reader,order,rows,flat)
                results[strategy]=dict(headers=views[0],nearby=views[1],seeds=used,unmatched=unmatched,
                    firstStage=[[r["d"],r["p"],r["id"],r["rank"]] for r in rows[:10]],lookupMs=lookup_ms,pairedRenderMs=(perf_counter()-start)*1000)
            body=dict(id=uid,baseSHA=seal["receipts"][uid],baseLookupSeconds=prior["lookupSeconds"],
                      results=results,orderSHA=study.filehash(folder/(uid+".npy")))
            f.write_bytes(gzip.compress(json.dumps(body,separators=(",",":")).encode(),mtime=0))
        receipts[uid]=study.filehash(f)
    db.close();reader.db.close()
    study.write_once(index.OUT/(kind+"-search.json"),dict(questions=len(qs),packets=receipts,
            index=study.filehash(index.OUT/"index.json"),reader=study.filehash(index.OUT/"reader-lock.json")))
    print("Sealed",kind,len(receipts),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("kind",choices=["freeze","bm25","hybrid"]);a=cli.parse_args()
    if a.kind=="freeze":freeze()
    else:run(a.kind)
