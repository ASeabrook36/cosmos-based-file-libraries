"""Freeze disjoint public release questions and databases independently of all source query outputs."""
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.tables import clean
from demo.library_transfer.sql_scalar_holdout import fetch
from demo.library_transfer.sql_table_transfer import prepare as src

OUT = study.RECORDS / "row-selection"
HERE = Path(__file__).parent
SEED = "untouched-readonly-projection/20261207/v1"


def norm(s):
    return " ".join(re.findall(r"\w+", s.casefold()))


def sql_key(s):
    # Preserve literal boundaries. Lowercasing string literals here conservatively removes more near duplicates.
    return tuple(t.casefold() for t in re.findall(r"""'(?:(?:'')|[^'])*'|"(?:(?:"")|[^"])*"|\w+|[^\s]""", s.strip().rstrip(";")))


def all_originals(z):
    spider={}
    for split in ("test","dev","train_spider"):
        for i,q in enumerate(json.loads(z.read("spider_data/"+split+".json"))):
            spider[f"{split}-{i}"]=q
    kaggle={}
    for db in fetch.D:
        for i,q in enumerate(json.loads((fetch.CACHE/(db+"_test.json")).read_bytes())):
            kaggle[f"{db}-{i}"]=q
    return spider,kaggle


def fingerprint(q):
    return (q["db_id"].casefold(), src.compact(q["sql"]).casefold())


def run():
    assert study.filehash(src.ARCHIVE)==src.SHA
    source_locks={}; previous=[]; extra_wordings=set()
    def prior(rel):
        path=study.RECORDS/rel
        source_locks[rel]=study.filehash(path)
        return study.read(path)
    previous.extend(prior("sql-table-transfer/selection.json")["selected"])
    previous.extend(prior("sql-scalar-semantics/selection.json")["questions"].values())
    previous.extend(prior("sql-scalar-holdout/selection.json")["queries"])
    prior_db={x["db"] for x in previous}
    for f in ("bird-table-transfer","bird-table-nonnull","bird-large-counts"):
        for q in prior(f+"/selection.json")["selected"]:
            if isinstance(q,dict) and q.get("question"):extra_wordings.add(norm(q["question"]))
    for panel in "AB":
        mixed=prior(f"mixed-operations/{panel}/table/neutral.json")
        extra_wordings.update(norm(x["question"]) for x in mixed)
    gold=prior("mixed-operations/B/table/gold.json")
    with ZipFile(src.ARCHIVE) as z:
        spider,kaggle=all_originals(z)
        allr=spider|kaggle
        previous += [{"id":q["releaseId"],"db":spider[q["releaseId"]]["db_id"]} for q in gold.values()]
        prior_db.update(q["db"] for q in previous)
        historical=[allr[q["id"]] for q in previous]
        previous_text={norm(q["question"]) for q in historical}|extra_wordings
        previous_ast={fingerprint(q) for q in historical}
        previous_sql={(q["db_id"],sql_key(q["query"])) for q in historical}
        released={**{k:v for k,v in spider.items() if k.startswith("test-")},**kaggle}
        rows=[]; rejected=[]; used_q=set(); used_sql=set(); used_ast=set(); dbs={}; inputs={}
        ordered=sorted(released,key=lambda k:src.digest(SEED+"/cohort/"+k))
        for uid in ordered:
            q=released[uid]; ds="Spider" if uid in spider else "KaggleDBQA"; db=q["db_id"]
            a=fingerprint(q); w=norm(q["question"]); s=db,sql_key(q["query"])
            why=next((why for yes,why in [
                (not clean(" ".join((db.replace("_"," "),q["question"],q["query"].replace("_"," ")))),"topic"),
                (w in previous_text,"previous question"),(s in previous_sql or a in previous_ast,"previous program"),
                (w in used_q,"duplicate question"),(a in used_ast or s in used_sql,"duplicate program")
            ] if yes),None)
            if why:
                rejected.append(dict(id=uid,corpus=ds,reason=why)); continue
            used_q.add(w); used_sql.add(s); used_ast.add(a)
            if db not in dbs:
                if ds=="Spider":
                    member=src.original("test",db); path=src.cache_db(z,member)
                else:
                    member=db+".sqlite";path=fetch.CACHE/member
                dbs[db]=dict(member=member,sha256=study.filehash(path),bytes=path.stat().st_size,corpus=ds,previouslyTestedDatabase=db in prior_db)
            rows.append(dict(id=uid,corpus=ds,db=db,question=q["question"],query=q["query"],astSHA=src.digest(a[1])))
        for db in fetch.D:
            p=fetch.CACHE/(db+"_test.json");inputs[p.name]=study.filehash(p)
    study.write_once(OUT/"selection.json",dict(seed=SEED,protocol=study.filehash(HERE/"protocol.md"),generator=study.filehash(Path(__file__)),spiderArchive=src.SHA,kaggleMirror=fetch.PIN,kaggleQuestions=inputs,previous=source_locks,previousQuestions=len(previous_text),previousPrograms=len(previous_ast),previousDatabases=sorted(prior_db),databaseRevisions=dbs,rows=rows,rejected=rejected,upstream=len(released),accepted=len(rows),excluded=Counter(x["reason"] for x in rejected)))
    print(len(rows),"fresh unique published programs",dict(Counter(x["corpus"] for x in rows)),len(dbs),"originals",flush=True)


if __name__=="__main__":
    run()
