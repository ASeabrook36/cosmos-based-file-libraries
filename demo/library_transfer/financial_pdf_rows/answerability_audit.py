"""Mask actual same-row openings and prespecify an evidence-only human reading."""
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, score, search as base
from . import index

OUT = index.OUT / "answerability"


def h(*parts):
    return hashlib.sha256("/".join(map(str, ("financial-printed-operand-v1", *parts))).encode()).hexdigest()


def make():
    OUT.mkdir(exist_ok=True)
    source = Path(__file__).parent
    study.write_once(OUT/"design-lock.json", dict(protocol=study.filehash(source/"answerability_protocol.md"),
        code=study.filehash(Path(__file__)), packets=study.filehash(index.OUT/"bm25-search.json"),
        baseline=study.filehash(index.OUT/"bm25-results.json")))
    measured = study.read(index.OUT/"bm25-results.json")
    qs = {q["financebench_id"]:q for q in prepare.read_lines(prepare.QUEST)}
    docs = study.read(prepare.OUT/"documents.json")
    by_id = {d["id"]:d for d in docs}
    pages = base.PageView(docs)
    db = sqlite3.connect(f"file:{index.DB}?mode=ro", uri=True)
    pool = defaultdict(list)
    for m in measured["rows"]:
        key=m["id"]; q=qs[key]; official={addr for addr,_ in score.evidence(q,by_id)}
        raw=json.loads(gzip.decompress((index.OUT/"bm25"/(key+".json.gz")).read_bytes()))
        per_q=[]
        for locator,v in raw["results"].items():
            for j,r in enumerate(v["seeds"]):
                d,p=r["doc"],r["page"];addr=(d,p);doc=docs[d];page=pages[addr];src=page["text"]
                a,b=db.execute("select a,b from coords where id=?",(r["row"],)).fetchone()
                static=[(src[u:w]) for address,u,w in v["headers"]["blocks"][j] if tuple(address)==addr]
                dynamic=[(src[u:w]) for address,u,w in v["nearby"]["blocks"][j] if tuple(address)==addr]
                assert src[a:b] in static and src[a:b] in "\n".join(dynamic)
                per_q.append(dict(case=key,locator=locator,row=r["row"],file=doc["id"],page=p+1,question=q["question"],
                    line=src[a:b],headers="\n".join(static),nearby="\n".join(dynamic),official=(doc["gitBlob"],p) in official,
                    salt=h(key,locator,r["row"])))
        if not per_q:continue
        matches=[r for r in per_q if r["official"]]
        if matches: group="returned row on marked page"; permitted=matches
        else:
            group="other marked table label/value" if m["markedExcerptMatchesLabelAndValue"] else "other active question"
            permitted=per_q
        pick=min(permitted,key=lambda r:r["salt"])
        pool[group].append(pick)
    named=["returned row on marked page","other marked table label/value","other active question"]
    for g in named:pool[g].sort(key=lambda r:h("pick",r["case"]))
    count=[min(n,len(pool[g])) for g,n in zip(named,[8,12,4])]
    for k in (1,2,0):
        count[k]+=min(24-sum(count),len(pool[named[k]])-count[k])
    chosen=[(g,r) for g,n in zip(named,count) for r in pool[g][:n]]
    assert len({r["case"] for _,r in chosen})==len(chosen)==24
    forms=[[],[]];key=[]
    for i,(g,r) in enumerate(sorted(chosen,key=lambda x:h("split",x[1]["case"]))):
        cid=h("mask",r["case"])[:12];methods=["headers","nearby"]
        if int(h("first",r["case"]),16)%2:methods.reverse()
        forms[i%2].append(dict(id=cid,question=r["question"],sourceFile=r["file"],physicalPage=r["page"],
                                    selectedRow=r["line"],first=r[methods[0]],second=r[methods[1]]))
        key.append(dict(id=cid,questionID=r["case"],stratum=g,locator=r["locator"],row=r["row"],first=methods[0],reviewer=i%2+1))
    rubric=("Use only the original question, cited original file name/page, selected physical row, and two independently ordered "
        "excerpts of that same row, preserving their printed layout. Do not infer a period from the filing name alone when multiple annual values appear. "
        "Do not assume the issuer or topic is right merely because a label matches. An authentic equivalent operand outside a guessed target can count. "
        "For operand use yes, uncertain, or no: does the selected row contain one of the actual operands called for in this question, "
        "possibly in combination with other evidence? For each first/second excerpt rate level as complete (sufficient for whole answer), "
        "operand (one qualified usable input, but more are needed), ambiguous (plausible requested number but cannot assign relevant period, scope, or unit), "
        "or none (irrelevant or wrong metric/entity/period). Rate period and units separately as established, unclear, or unnecessary for this question. "
        "If the row is unrelated, use unclear for a required qualifier. Preserve uncertainty. Save an array of {id, operand, first:{level,period,units}, "
        "second:{level,period,units},reason} with a specific short reason. Do not use other files or results.")
    for i,f in enumerate(forms,1):study.write_once(OUT/f"blind-{i}.json",dict(rubric=rubric,cards=f))
    study.write_once(OUT/"selection.json",dict(populations={g:len(pool[g]) for g in named},
        inactive=138-sum(len(pool[g]) for g in named),sample=dict(zip(named,count)),key=key,inputs=len(measured["rows"])))
    db.close()
    print("selected",count,"of",[len(pool[g]) for g in named])


if __name__=="__main__":make()
