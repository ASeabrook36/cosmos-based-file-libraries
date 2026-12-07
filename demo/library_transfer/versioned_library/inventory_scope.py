"""Check whether a version inventory really describes the specific source named in a legal question."""

import hashlib
import re
from collections import defaultdict,Counter
from pathlib import Path

import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import prepare,routing

OUT=prepare.OUT/"inventory-scope"


def words(text):
    return " ".join(re.findall(r"[a-z0-9]+",text.casefold()))


def match(question,titles):
    q=" "+words(question)+" "
    candidates=[(len(words(t)),i) for i,group in titles.items() for t in group if " "+words(t)+" " in q]
    if not candidates: return set()
    best=max(n for n,i in candidates)
    return {i for n,i in candidates if n==best}


def prepare_set():
    OUT.mkdir(exist_ok=True)
    base=prepare.OUT/"Legal"
    ds=study.read(base/"documents.json")
    orig=prepare.raw("Legal")
    names=defaultdict(set); members=defaultdict(list)
    for i,d in enumerate(ds):
        group=(d["category"],d["series"])
        ident=prepare.digest("|".join(group))[:10]
        body=(orig/d["path"]).read_bytes().decode().splitlines()
        title=body[0].strip("# ").strip()
        names[ident].add(title); members[ident].append(i)
    roster={k:sorted(v) for k,v in sorted(names.items())}
    old={r["question"] for path in ("questions.json","audit-questions.json") for r in study.read(base/path)}
    release=prepare.DATA/"Legal/evaluation/evaluation_set.parquet"
    # Selection uses only original released wording and type. Keys and native outputs are excluded.
    selected=sorted({r["question"] for r in pq.read_table(release,columns=["type","question"]).to_pylist()
                     if r["type"]=="Version Listing & Inquiry" and r["question"] not in old
                     and not prepare.EXCLUDE.search(r["question"])},
                    key=lambda q:prepare.digest("versionqa-unseen-source-scope/"+q))
    qs=[dict(id=prepare.digest("neutral-scope/"+q)[:14],question=q) for q in selected]
    subset=qs[:12]
    study.write_once(OUT/"questions.json",qs)
    study.write_once(OUT/"blind-form.json",dict(
        rubric="Use only the printed section headings in the roster and each original question. "
               "Return an array of {id,article,reason} with the roster key or null if the literal scope cannot be "
               "identified uniquely. Give a short reason when qualifiers matter. A top-level Part is distinct "
               "from a Part inside a Schedule. This is document scope only; do not compute the answer or use retrieval.",
        articles=roster,cases=subset))
    study.write_once(OUT/"lock.json",dict(
        exclusion="All questions previously used for live answering or human-audited source exposure, by exact wording. "
                  "Choose all distinct untested official legal inventory questions; independent source audit takes first "
                  "12 under deterministic SHA ordering. No answer or source outcome selected these.",
        questionSHA256=study.filehash(OUT/"questions.json"),formSHA256=study.filehash(OUT/"blind-form.json"),
        source=study.filehash(base/"documents.json"),code=study.filehash(Path(__file__))))
    return ds,roster,members,qs


def evaluate():
    ds,roster,members,qs=prepare_set()
    labels={x["id"]:x for x in study.read(OUT/"blind-review.json")}
    assert labels.keys()=={q["id"] for q in qs[:12]}
    per={}
    for q in qs:
        i=q["id"]; text=q["question"]
        ids,named=routing.subject(text,ds)
        listing=routing.intent(text,ds)[0]
        current={k for k,v in members.items() if set(v)&set(ids)} if named and listing else set()
        exact=match(text,roster)
        rows={}
        for arm,series in (("frozenSubject",current),("uniqueFullTitle",exact if len(exact)==1 else set())):
            dates=sorted({ds[j]["version"] for k in series for j in members[k]})
            rows[arm]=dict(articles=sorted(series),dates=dates)
            if i in labels and labels[i]["article"] is not None:
                target=labels[i]["article"]
                expected={ds[j]["version"] for j in members[target]}
                rows[arm].update(exactlyRequestedSource=series=={target},exactInventory=set(dates)==expected)
        per[i]=rows
    stats={}
    for arm in ("frozenSubject","uniqueFullTitle"):
        allrows=[v[arm] for v in per.values()]
        audited=[v for v in allrows if "exactInventory" in v]
        stats[arm]=dict(n=len(qs),singleSource=sum(len(v["articles"])==1 for v in allrows),
                        multiSource=sum(len(v["articles"])>1 for v in allrows),noRoute=sum(not v["articles"] for v in allrows),
                        auditedN=len(audited),correctScope=sum(v["exactlyRequestedSource"] for v in audited),
                        correctDates=sum(v["exactInventory"] for v in audited))
    study.write_once(OUT/"results.json",dict(summary=stats,rows=per,reviewer=study.filehash(OUT/"blind-review.json")))
    print(stats,flush=True)


if __name__=="__main__":
    import sys
    prepare_set() if sys.argv[1:]==["freeze"] else evaluate()
