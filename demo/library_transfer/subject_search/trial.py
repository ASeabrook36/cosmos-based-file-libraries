"""Freeze the subject-occurrence policy once, then run it across unlike libraries and scopes."""
import argparse
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.subject_search.reader import SubjectSearch

PANELS={"u1":("u1-base","U1"),"u2":("u2-base","U2"),"unscoped":("unscoped","Authored-unscoped"),
        "primary":("primary","Primary"),"scope-b":("external-b-scoped","Published-B"),"scope-c":("external-c-scoped","Published-C")}


def run(panel,out,tmp):
    stage,geometry=PANELS[panel]
    root=study.root_for(stage)
    d,base=study.verify_seal(root)
    f=study.ROOT/d["fixture"]
    here=Path(__file__).parent
    out.mkdir(parents=True,exist_ok=True)
    study.write_once(out/"method.json",dict(files={n:study.filehash(here/n) for n in ("reader.py","trial.py","protocol.md")},
                              allStages={s:study.filehash(study.root_for(s)/"freeze.json") for s,_ in PANELS.values()}))
    sub=out/panel
    sub.mkdir(exist_ok=True)
    if not (sub/"packets.json").is_file():
        opened={}
        with DenseEncoder(tmp/("depth-"+panel+".sqlite")) as encoder:
            lib=ScopedLibrary(f/"corpus",encoder,study.read(f/"provenance.json").get("files",{}))
            rows=[]
            try:
                for q in study.read(root/"questions.json"):
                    assert set(q)=={"question","id"}
                    resolved=lib.resolver.resolve(q["question"])
                    if resolved.document not in opened:
                        opened[resolved.document]=SubjectSearch(lib.get_engine(resolved.document))
                    reader=opened[resolved.document]
                    tm=perf_counter()
                    arms,anchor=reader.packets(resolved.query)
                    shared=(perf_counter()-tm)*1000
                    for v in arms.values():
                        study.check_sources(v,{k:(reader.engine.digests[k],v1) for k,v1 in reader.engine.lines.items()},900)
                    if anchor is None:
                        assert all(arms[a]["text"]==base[q["id"]]["flat"]["text"] for a in arms)
                    rows.append(dict(id=q["id"],scope=resolved.document,anchor=anchor,arms=arms,allThreeLookupMs=shared))
                study.write_once(sub/"packets.json",rows)
            finally:
                for search in opened.values():search.close()
                lib.close()
    evaluator=ProofCoverage(geometry)
    table=[]
    other=study.root_for("raw-"+stage)
    if (other/"freeze.json").exists():
        _,raw=study.verify_seal(other)
    else:raw=base
    for q in study.read(sub/"packets.json"):
        i=q["id"]
        arms={a:q["arms"][a] for a in q["arms"]}
        arms.update({a:base[i][a] for a in ("flat","nearby","structure")})
        if "raw425_neighbor" in raw[i]:arms["raw425_neighbor"]=raw[i]["raw425_neighbor"]
        table.append(dict(id=i,eligible=q["anchor"] is not None,
                          scores={a:evaluator.score(i,v) for a,v in arms.items()}))
    summary=defaultdict(int)
    for r in table:
        for a,v in r["scores"].items():summary[a]+=int(v is True)
    result=dict(panel=panel,n=len(table),scoreable=sum(r["scores"]["flat"] is not None for r in table),
                eligible=sum(r["eligible"] for r in table),summary=dict(summary),rows=table)
    study.write_once(sub/"source-results.json",result)
    print(panel,result["eligible"],result["scoreable"],result["summary"],flush=True)


if __name__=="__main__":
    c=argparse.ArgumentParser(description=__doc__)
    c.add_argument("--panels",nargs="+",choices=PANELS,required=True)
    c.add_argument("--out",type=Path,required=True)
    c.add_argument("--temp",type=Path,required=True)
    a=c.parse_args()
    for p in a.panels:run(p,a.out,a.temp)
