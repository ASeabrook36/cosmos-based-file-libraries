"""Test two source-only revision heuristics on an independently maintained, committed document library."""

import collections
import hashlib
import itertools
from pathlib import PurePosixPath
import re
import subprocess

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import lineage_purity as purity, prepare
from demo.library_transfer.linked_tables.outcomes import load


def git(*cmd, data=None):
    return subprocess.check_output(["git", *cmd], input=data)


def documents(path):
    p=PurePosixPath(path)
    return p.suffix.lower() in (".md",".rst",".txt") and (len(p.parts)==1 or p.parts[0]=="docs")


def lineage():
    head=git("rev-parse","HEAD").decode().strip()
    revisions=git("rev-list","--first-parent","--reverse",head).decode().splitlines()
    empty=git("hash-object","-t","tree","--stdin",data=b"").decode().strip()
    parent=empty
    live={}
    variants={}
    renames=[]
    identity_transfers=[]
    for commit in revisions:
        changes=git("diff","--name-status","-M50%","-z",parent,commit).decode().rstrip("\x00")
        if not changes:
            parent=commit
            continue
        entries=iter(changes.split("\x00"))
        for status in entries:
            old=next(entries)
            path=next(entries) if status[0] in "RC" else old
            if status.startswith("R"):
                previous=live.pop(old,None)
                if documents(old) and documents(path):
                    renames.append([old,path])
                if previous and documents(path): live[path]=previous
            if status=="D":
                live.pop(old,None)
                continue
            if not documents(path):
                continue
            if path not in live:
                live[path]=hashlib.sha256((commit+"/"+path).encode()).hexdigest()[:20]
            handle=live[path]
            raw=git("show",commit+":"+path)
            blob=hashlib.sha256(raw).hexdigest()
            key=(handle,blob)
            if key in variants:
                if variants[key]["path"]!=path:
                    identity_transfers.append([variants[key]["path"],path])
                continue
            text=raw.decode("utf-8",errors="replace")
            title=next((match[1].strip() for l in text.splitlines()[:24] if
                        (match:=re.fullmatch(r"#\s+(.+)",l))),None)
            version=purity.printed(text,"Version")
            url=purity.printed(text,"Source")
            variants[key]=dict(path=path,series=(handle,),revision=commit,hash=blob,
                               keys=dict(firstHeading=title,versionMaskedURL=purity.public_url(url,version),
                                         bareFilename=PurePosixPath(path).name,stableGitPath=path,
                                         connectorObject=handle))
        parent=commit
    rows=list(variants.values())
    return dict(head=head,firstParentCommits=len(revisions),distinctDocumentIdentities=len({r["series"] for r in rows}),
                distinctBodyRevisions=len(rows),renames=renames,identicalBodyAtNewPath=identity_transfers,
                methods={m:purity.pair_metrics(rows,m) for m in rows[0]["keys"]},
                coverage={m:sum(bool(r["keys"][m]) for r in rows) for m in rows[0]["keys"]},
                eligiblePaths="Committed .md, .rst and .txt files at repository root or under docs/; dirty files excluded",
                truth="An unchanged path within its lifetime or an adjacent first-parent Git rename at 50% similarity. "
                      "Deleted then re-added paths start a fresh identity. Deduplicate equal body SHA per lineage. "
                      "This is independently observed connector lineage and cannot prove human semantic continuity.")


def displayed_differences(domain):
    base=prepare.OUT/domain
    docs=study.read(base/"documents.json")
    source=[(prepare.raw(domain)/d["path"]).read_bytes().decode() for d in docs]
    coords=load(base/"coordinates.json.gz")["changes"]
    result={}
    for name in ("native","source-hybrid","source-bm25"):
        folder=base if name=="native" else base/name
        packets=load(folder/"packets.json.gz")
        rows=[]
        for packet in packets:
            selected=packet["route"]["changeEdges"]
            if not selected: continue
            view=packet["views"]["differences"]
            emitted=collections.defaultdict(list)
            for k,a,b,typ in view["ranges"]:
                if typ=="text": emitted[k].append((a,b))
            matches=[]
            for i in selected:
                pair=coords[i]
                bounds=[any(a<=lo and hi<=b for a,b in emitted[doc]) for doc,lo,hi in pair]
                aa,bb=(source[doc][lo:hi] for doc,lo,hi in pair)
                matches.append(dict(index=i,bothSidesFullyShown=all(bounds),sameWords=aa.split()==bb.split()))
            rows.append(dict(id=packet["id"],pairs=matches))
        allpairs=list(itertools.chain.from_iterable(r["pairs"] for r in rows))
        result[name]=dict(allQuestions=len(packets),triggered=len(rows),selected=len(allpairs),
                          wholeBothSides=sum(x["bothSidesFullyShown"] for x in allpairs),
                          identicalWords=sum(x["sameWords"] for x in allpairs),
                          anyFullyShownDifferentPair=sum(any(x["bothSidesFullyShown"] and not x["sameWords"] for x in r["pairs"]) for r in rows),
                          rows=rows)
    return result


if __name__=="__main__":
    out=prepare.OUT/"lineage-purity"
    out.mkdir(exist_ok=True)
    result=dict(independentGitHistory=lineage(),returnedDifferences={k:displayed_differences(k) for k in prepare.REVISIONS})
    study.write_once(out/"transfer-and-display.json",result)
    a=result["independentGitHistory"]
    print(a["firstParentCommits"],a["distinctDocumentIdentities"],a["distinctBodyRevisions"],a["coverage"],
          {k:(v["correctPairs"],v["falseLinks"],v["missed"]) for k,v in a["methods"].items()},flush=True)
    for k,d in result["returnedDifferences"].items():
        print(k,{n:{x:y for x,y in v.items() if x!="rows"} for n,v in d.items()},flush=True)
