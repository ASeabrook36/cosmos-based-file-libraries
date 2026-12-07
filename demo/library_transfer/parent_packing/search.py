"""Pick small original passages from the exact same official and lexical candidate pool."""
import argparse
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.conversation.packets import Collection,key,squash,upstream
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid,slices,tokens


def fragments(db,q,published):
    col = Collection(db,q["domain"])
    priors = {}
    for rank,(addr,excerpt) in enumerate(published):
        name,a,b = col.original_span(addr,excerpt)
        for row in col.touching(name,a,b):
            priors[row]=max(priors.get(row,0),12/(12+rank))
    for j,row in enumerate(col.lexical(squash(q))):
        priors[row]=max(priors.get(row,0),.65*12/(12+j))
    expanded = dict(priors)
    for row,prior in priors.items():
        for neighbor in col.context(row):
            if neighbor is not None:
                expanded[neighbor]=max(expanded.get(neighbor,0),.6*prior)
    items=[]
    for r,prior in sorted(expanded.items()):
        ident,start,end,title,parent,body = db.execute(
            """SELECT c.id,c.start,c.end,d.title,d.parent,d.body FROM chunks c JOIN docs d ON
            c.domain=d.domain AND c.id=d.id WHERE c.rowid=?""",(r,)).fetchone()
        raw = body[start:end]
        # Group the original physical lines; never discard source interior or invent a line.
        p = 0
        pieces = []
        for line in raw.splitlines(keepends=True):
            for a,b in slices(line.rstrip("\r\n")):
                pieces.append((start+p+a,start+p+b))
            p += len(line)
        units=[]
        for a,b in pieces:
            if units and tokens(body[units[-1][0]:b])<=110:
                units[-1]=(units[-1][0],b)
            else:
                units.append((a,b))
        for a,b in units:
            items.append(dict(record=ident,parent=parent,block=r,a=a,b=b,text=body[a:b],
                              title=title,prior=prior,revision=hashlib.sha256(body.encode()).hexdigest()))
    return items


def choose(items,score,unit):
    deck=[]
    sources=[]
    seen=Counter()
    remaining=set(range(len(items)))
    groups=[r[unit] for r in items] if unit else list(range(len(items)))
    local=defaultdict(list)
    for g,s in zip(groups,score,strict=True):
        local[g].append(s)
    parent_strength={g:float(np.mean(sorted(v)[-2:])) for g,v in local.items()}
    # Short display handles resolve to the per-response manifest with full source identity and offsets.
    while remaining:
        def priority(i):
            g=groups[i]
            value=score[i] if not unit else .72*score[i]+.28*parent_strength[g]-.12*min(3,seen[g])
            return (-value,i)
        i=min(remaining,key=priority)
        remaining.remove(i)
        r=items[i]
        first=not any(x["record"]==r["record"] for x in sources)
        prefix=(r["title"]+"\n") if first and r["title"] else ""
        card=f"[{len(deck)+1}] "+prefix+r["text"]
        view="\n\n".join(deck+[card])
        if tokens(view)>900:
            continue
        deck.append(card)
        sources.append({k:r[k] for k in ("record","a","b","revision")})
        seen[groups[i]]+=1
        if tokens(view)>=885:
            break
    return dict(tokens=tokens("\n\n".join(deck)),sources=sources,
                renderedSHA256=hashlib.sha256("\n\n".join(deck).encode()).hexdigest())


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for f in ("db","upstream","cache","out"):
        cli.add_argument("--"+f,required=True,type=Path)
    a=cli.parse_args()
    a.out.mkdir(exist_ok=True,parents=True)
    here=Path(__file__).parent
    study.write_once(a.out/"lock.json",dict(method=study.filehash(Path(__file__)),protocol=study.filehash(here/"protocol.md"),
                           originalStudies=[study.filehash(study.root_for("conversation-"+p)/"freeze.json") for p in "ab"]))
    db=sqlite3.connect(f"file:{a.db}?mode=ro",uri=True)
    pub=upstream(a.upstream)
    with DenseEncoder(a.cache) as enc:
        for panel in "AB":
            out=[]
            for q in study.read(study.RECORDS/"conversations"/panel/"queries.json"):
                origin=key(q["domain"],[*q["history"],dict(speaker="user",text=q["question"])])
                items=fragments(db,q,pub[origin])
                h=Hybrid([r["title"]+"\n"+r["text"] for r in items],enc)
                query=squash(q)
                score=h.scores(query,enc.encode([query])[0]); h.db.close()
                score=.6*score/score.max()+.4*np.array([r["prior"] for r in items])
                arms={name:choose(items,score,unit) for name,unit in (("focused",None),("block","block"),("file","parent"))}
                out.append(dict(id=q["id"],domain=q["domain"],candidateFragments=len(items),arms=arms))
            study.write_once(a.out/(panel+".json"),out)
            print(panel,len(out),"frozen search packets",flush=True)
    db.close()


if __name__=="__main__":
    main()
