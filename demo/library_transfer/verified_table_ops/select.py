"""Select genuine questions from untouched original WTQ tables, before exposing answers to planners."""
import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.heading_confirm import prepare as history
from demo.library_transfer.mixed_relationships import selection_common as prior
from demo.library_transfer.paper_replication.selection import UNSUITABLE

OUT=study.RECORDS/"verified-table-operations"
HERE=Path(__file__).parent
ZIP=history.select.DATA/"wtq-original.zip"
COMMIT="7d455a5a707b96341ef72aff9428749d443d8aa9"
PREFIX=f"WikiTableQuestions-{COMMIT}/"
QUANTITY=re.compile(r"\b(how (many|much)|number of|count|total|sum|average|mean|difference|more than|less than|most|least|fewest|highest|lowest|largest|smallest|maximum|minimum)\b",re.I)


def order(tag,value):return history.select.digest("wtq-typed-action-20261207/"+tag+"/"+str(value))


def decode(value):
    return value.replace(r"\n","\n").replace(r"\p","|").replace("\\\\","\\")


def run():
    if (OUT/"selection-lock.json").exists():return
    OUT.mkdir(exist_ok=True)
    hist=history.history(); seen=set(hist["titles"]); prompts=set(hist["claims"])
    for p in "AB":
        seen.update(prior.title(d["title"]) for d in study.read(history.OUT/p/"library.json"))
    split={}; forms=defaultdict(list)
    with zipfile.ZipFile(ZIP) as z:
        path="data/pristine-unseen-tables.tsv"; raw=z.read(PREFIX+path)
        cases=list(csv.DictReader(io.StringIO(raw.decode()),delimiter="\t"))
        assert len(cases)==4344 and len({r["context"] for r in cases})==421
        meta={}
        for c in {r["context"] for r in cases}:
            loc=c.replace("csv","page").replace(".page",".json")
            meta[c]=json.loads(z.read(PREFIX+loc))
        held=set()
        for panel in "AB":
            neutral=[]; keys=[]; documents=[]; source=OUT/panel/"tables";source.mkdir(parents=True,exist_ok=True)
            for group,top in (("natural",24),("quantity_wording",48)):
                count=0
                for row in sorted(cases,key=lambda r:order(panel+"/"+group,r["id"])):
                    q=row["utterance"]; title=meta[row["context"]]["title"]; n=prior.title(title); kw=prior.norm(q)
                    if n in seen or kw in prompts or row["context"] in held or UNSUITABLE.search(q) or UNSUITABLE.search(title):
                        continue
                    if group!="natural" and not QUANTITY.search(q):continue
                    uid=order("id",row["id"])[:16]; doc=order("table",row["context"])[:16]
                    sources={}
                    for ext in ("tsv","csv","html"):
                        origin=row["context"].removesuffix("csv")+ext
                        b=z.read(PREFIX+origin);(source/(doc+"."+ext)).write_bytes(b)
                        sources[ext]=dict(origin=origin,sha256=history.select.digest(b))
                    meta_file=meta[row["context"]]
                    study.write_once(source/(doc+".metadata.json"),meta_file)
                    documents.append(dict(document=doc,title=title,releaseContext=row["context"],source=sources))
                    neutral.append(dict(id=uid,question=q,document=doc,title=title,cohort=group))
                    keys.append(dict(id=uid,releaseId=row["id"],answer=[decode(s) for s in row["targetValue"].split("|")]))
                    seen.add(n);prompts.add(kw);held.add(row["context"]);count+=1
                    if count==top:break
                assert count==top
            root=OUT/panel
            for nm,value in (("questions.json",neutral),("documents.json",documents),("eval/answers.json",keys)):
                study.write_once(root/nm,value)
            split[panel]={p:study.filehash(root/p) for p in ("questions.json","documents.json","eval/answers.json")}
            for group,top in (("natural",2),("quantity_wording",4)):
                subset=sorted((r for r in neutral if r["cohort"]==group), key=lambda r:order("plan",r["id"]))
                for reviewer in range(2):
                    for r in subset[reviewer*top:(reviewer+1)*top]:
                        lines=(source/(r["document"]+".tsv")).read_text().splitlines()
                        members=[[decode(s) for s in line.split("\t")] for line in lines]
                        forms[reviewer].append(dict(id=r["id"],question=r["question"],title=r["title"],
                                                   headers=members[0],sample=members[1:4],numberOfDataRows=len(members)-1))
        for reviewer,rows in forms.items():
            assert len(rows)==12
            # Avoid leaking row counts, which are themselves an answer on some questions.
            for r in rows:del r["numberOfDataRows"]
            study.write_once(OUT/"blind-plans"/f"reviewer-{reviewer+1}.json",rows)
        study.write_once(OUT/"selection-lock.json",dict(archiveSHA256=study.filehash(ZIP),release=COMMIT,publisherQuestionsSHA256=history.select.digest(raw),
                         originalPossible=len(cases),originalTables=len(meta),selected=144,distinctArticles=144,panels=split,
                         protocol=study.filehash(HERE/"protocol.md"),source=study.filehash(Path(__file__)),
                         auditForms={str(i+1):study.filehash(OUT/"blind-plans"/f"reviewer-{i+1}.json") for i in range(2)}))


if __name__=="__main__":run()
