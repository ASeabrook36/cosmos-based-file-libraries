"""Evaluate a prospectively frozen switch between already captured, byte-identical native source returns."""

from collections import Counter,defaultdict
from pathlib import Path

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.versioned_library import native,prepare,reader

DEST=prepare.OUT/"passage-first"


def choose(route):
    if route["inventory"]:
        return "inventory","inventory"
    if route["changeIntent"] and route["changeEdges"] and len(set(route["versions"]))>=2 and route["matchedVersionGroups"]>=2:
        return "flat","differences"
    return "flat","flat"


def freeze():
    DEST.mkdir(exist_ok=True)
    routes={}
    for d in prepare.REVISIONS:
        data=prepare.OUT/d
        assert study.filehash(data/"packets.json.gz")==study.read(data/"packets-lock.json")["packets"]
        for row in load(data/"packets.json.gz"):
            a,b=choose(row["route"])
            routes[row["id"]]=dict(domain=d,inventoryOnly=a,passageFirst=b,
                                  frozenView=row["views"][b]["sha"],frozenInventory=row["views"][a]["sha"])
    study.write_once(DEST/"protocol.json",dict(
        protocol="Secondary policy selected after the published auditor-line source tests and before opening any native grades. "
                 "Use exactly the source-backed inventory when the frozen reader recognizes a listing and emits entries. "
                 "On other queries, return the ordinary flat 500-token passage results. One candidate additionally switches "
                 "to the frozen paired change result only if the original parser saw change intent, emitted an edge and "
                 "matched at least two distinct supplied version labels to at least two version groups. No category, answer, "
                 "source score or new generation used. Estimate answers and model tokens/times by exact original receipt. "
                 "Latency on source policy switches is modeled from existing collection; service lookup speed is unmeasured.",
        files={d:study.filehash(prepare.OUT/d/"packets-lock.json") for d in prepare.REVISIONS},
        implementation=study.filehash(Path(__file__)),routes=routes,
    ))
    return routes


def run():
    routes=freeze()
    groups=defaultdict(lambda:defaultdict(dict))
    clusters={}
    authority=study.read(prepare.OUT/"authority-sensitivity/protocol.json")["mapping"]
    for d in prepare.REVISIONS:
        out=native.stage(d)
        grades={(v["tier"],v["id"],v["arm"]):v for v in study.read(out/"reviews.json")["rows"]}
        audits=study.read(out/"published-key-audit.json")
        for a in study.read(out/"answers.json"):
            i,t,k=a["id"],a["tier"],a["arm"]
            route=routes[i]
            clusters[i]=i
            report={"genre":d,"supported":grades[t,i,k]["supported"] and not a["failed"],
                    "correct":grades[t,i,k]["correct"] and not a["failed"],"receipt":a["receipt"],
                    "tokens":a["usage"].get("input_tokens",0)+a["usage"].get("output_tokens",0),
                    "seconds":None if a["elapsedMs"] is None else a["elapsedMs"]/1000}
            arms=[k,*(m for m in ("inventoryOnly","passageFirst") if route[m]==k)]
            for group in ("all",d,t,"routed-"+route["passageFirst"],"key-"+audits[i]):
                for label in arms:
                    assert label not in groups[group][t,i]
                    groups[group][t,i][label]=report
    summary={}
    import statistics
    for name,v in groups.items():
        arms=[*reader.ARMS,"inventoryOnly","passageFirst"]
        stats={};comp={}
        for a in arms:
            items=[pair[a] for pair in v.values()]
            times=[r["seconds"] for r in items if r["seconds"] is not None]
            stats[a]=dict(n=len(items),fullySupported=sum(r["supported"] for r in items),correct=sum(r["correct"] for r in items),
                          meanModelTokens=statistics.mean(r["tokens"] for r in items),
                          medianAnswerSeconds=statistics.median(times) if times else None)
            if a!="passageFirst":
                comp[a]=dict(question=paired(v,a,"passageFirst",clusters),
                             authority=paired(v,a,"passageFirst",{i:"/".join(p) for i,p in authority.items()}))
        summary[name]=dict(metrics=stats,comparisons=comp)
    study.write_once(DEST/"results.json",dict(
        freeze=study.filehash(DEST/"protocol.json"),routes=dict(Counter(r["passageFirst"] for r in routes.values())),
        summary=summary,
    ))


if __name__=="__main__":
    import sys
    freeze() if sys.argv[1:]==["freeze"] else run()
