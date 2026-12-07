"""Measure whether source identities, raw URL versions and emitted differences agree with the deposited series."""

import collections
import itertools
import math
import re
import urllib.parse

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import materials, prepare
from demo.library_transfer.linked_tables.outcomes import load

METHODS = ("firstHeading", "sourceURL", "versionMaskedURL", "originalParentPath")


def printed(text, key):
    for line in text.splitlines()[:10]:
        if line.startswith(key + ":"):
            return line.split(":",1)[1].strip()
    return None


def public_url(address, version):
    """Remove only an entire component displaying the exact printed revision; retain source and document path."""
    if address is None or not version:
        return None
    u=urllib.parse.urlsplit(address)
    if not u.netloc:
        return None
    v=version.casefold()
    labels={v,"v"+v,"latest-"+v,"latest-v"+v}
    segments=[]
    for s in u.path.split("/"):
        if s.casefold() in labels:
            segments.append("{revision}")
        elif "@" in s and s.rsplit("@",1)[1].casefold() in labels:
            segments.append(s.rsplit("@",1)[0]+"@{revision}")
        else:
            segments.append(s)
    host=u.netloc.casefold()
    first,sep,rest=host.partition(".")
    if sep and first in {v.replace(".","-"), ("v"+v).replace(".","-")}:
        host="{revision}."+rest
    return urllib.parse.urlunsplit((u.scheme.lower(),host,"/".join(segments),u.query,u.fragment))


def pair_metrics(rows,method):
    gold=collections.Counter(r["series"] for r in rows)
    found=collections.defaultdict(list)
    for r in rows:
        if r["keys"][method]:
            found[r["keys"][method]].append(r)
    true=sum(math.comb(n,2) for n in gold.values())
    called=hits=0
    merged=[]
    for key,group in found.items():
        families=collections.Counter(r["series"] for r in group)
        hits+=sum(math.comb(n,2) for n in families.values())
        called+=math.comb(len(group),2)
        if len(families)>1:
            merged.append(dict(key=key,series=[list(k) for k in families],examples=[r["path"] for r in group[:4]]))
    fragmented={}
    for series in gold:
        keys={r["keys"][method] for r in rows if r["series"]==series}
        if len(keys)>1:
            fragmented["/".join(series)]=sorted("" if k is None else k for k in keys)
    return dict(truePairs=true,proposedPairs=called,correctPairs=hits,falseLinks=called-hits,missed=true-hits,
                precision=hits/called if called else None,recall=hits/true if true else None,
                mixedGroups=merged,fragmentedSeries=fragmented)


def audit(domain):
    base=prepare.OUT/domain
    docs=study.read(base/"documents.json")
    raw=prepare.raw(domain)
    revision=prepare.REVISIONS[domain]
    assert prepare.git(raw,"rev-parse","HEAD").decode().strip()==revision
    original_files={}
    for ent in prepare.git(raw,"ls-tree","-r","-z",revision,"corpus").split(b"\0"):
        if ent:
            header,path=ent.split(b"\t",1)
            original_files[path.decode()]=header.decode().split()[-1]
    bodies=[]
    rows=[]
    for d in docs:
        blob=(raw/d["path"]).read_bytes()
        oid=original_files[d["path"]]
        import hashlib
        assert d["blob"]==oid==hashlib.sha1(b"blob "+str(len(blob)).encode()+b"\0"+blob).hexdigest()
        text=blob.decode()
        bodies.append(text)
        if d["kind"]=="changelog":
            continue
        url=printed(text,"Source"); version=printed(text,"Version")
        rows.append(dict(series=(d["kind"],d["category"],d["series"]),path=d["path"],id=d["id"],
                         originalVersion=version,declaredVersion=d["version"],
                         keys=dict(firstHeading=text.splitlines()[0].lstrip("# ").strip(),
                                   sourceURL=url,versionMaskedURL=public_url(url,version),
                                   originalParentPath=d["path"].rsplit("/",1)[0])))
    coordinates=load(base/"coordinates.json.gz")
    geo=collections.Counter()
    edges=collections.defaultdict(collections.Counter)
    for (a,lo,hi),(b,x,y) in coordinates["changes"]:
        left,right=docs[a],docs[b]
        # The raw connector manifest alone establishes the series for this comparison.
        assert all(left[k]==right[k] for k in ("kind","category","series"))
        ka,kb=materials.ordinal(left["version"]),materials.ordinal(right["version"])
        assert ka is not None and kb is not None and ka[0]==kb[0] and ka<kb
        assert 0<=lo<hi<=len(bodies[a]) and 0<=x<y<=len(bodies[b])
        ll,rr=bodies[a][lo:hi],bodies[b][x:y]
        for dest in (geo,edges[a,b]):
            dest["pairs"]+=1
            dest["sameExact"]+=int(ll==rr)
            dest["sameCollapsingWhitespace"]+=int(ll.split()==rr.split())
    compare={m:pair_metrics(rows,m) for m in METHODS}
    series=collections.defaultdict(list)
    for d in rows:
        series[d["series"]].append(d)
    cases={}
    source_lookup={d["path"]:i for i,d in enumerate(docs)}
    for s,group in series.items():
        versions=[materials.ordinal(d["declaredVersion"]) for d in group]
        skip=any(k is None for k in versions) or len(set(versions))!=len(versions) or len({k[0] for k in versions if k})!=1
        if skip:
            cases["/".join(s)]=dict(versions=[d["declaredVersion"] for d in group],ordered=False)
            continue
        ordered=[source_lookup[d["path"]] for _,d in sorted(zip(versions,group),key=lambda z:z[0])]
        pairs=[(a,b) for a,b in itertools.pairwise(ordered)]
        cases["/".join(s)]=dict(versions=[docs[d]["version"] for d in ordered],ordered=True,
                               comparableEdges=len(pairs),edgesWithChange=sum(e in edges for e in pairs))
        for k in (e for e in edges if docs[e[0]]["series"]==s[2]):
            assert k in pairs
    return dict(revision=revision,inputSHA256=study.filehash(base/"documents.json"),
                coordinatesSHA256=study.filehash(base/"coordinates.json.gz"),allSourceFiles=len(docs),
                snapshots=len(rows),distinctSeries=len(series),revisionStamped=sum(r["originalVersion"]==r["declaredVersion"]
                                                                                  for r in rows),
                sourceAndVersionPresent=sum(bool(r["originalVersion"] and r["keys"]["sourceURL"]) for r in rows),
                duplicateIdentities=compare,changeSourceSpans=dict(geo),distinctChangeEdges=len(edges),
                edgesWithAnyChangedPair=sum(v["sameCollapsingWhitespace"]<v["pairs"] for v in edges.values()),
                series=cases)


if __name__=="__main__":
    result={domain:audit(domain) for domain in prepare.REVISIONS}
    out=prepare.OUT/"lineage-purity"
    out.mkdir(exist_ok=True)
    study.write_once(out/"source-audit.json",result)
    for k,v in result.items():
        print(k,v["snapshots"],v["distinctSeries"],v["sourceAndVersionPresent"],v["distinctChangeEdges"],v["changeSourceSpans"],
              {m:(w["correctPairs"],w["falseLinks"],w["missed"]) for m,w in v["duplicateIdentities"].items()})
