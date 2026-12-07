import csv
import io
import json
import zipfile
from pathlib import Path
from demo.library_transfer.eval import study
from demo.library_transfer.verified_table_ops import select as old

OUT=study.RECORDS/"native-table-operations"
HERE=Path(__file__).parent


def order(kind,key):return old.history.select.digest("native-typed-action-transfer-20261207-v1/"+kind+"/"+str(key))


def run():
    if (OUT/"selection-lock.json").exists():return
    used=set(old.history.history()["titles"]);words=set(old.history.history()["claims"]); tables=set()
    for p in "AB":
        for d in study.read(old.OUT/p/"documents.json"):
            used.add(old.prior.title(d["title"]));tables.add(d["releaseContext"])
        words.update(old.prior.norm(r["question"]) for r in study.read(old.OUT/p/"questions.json"))
        used.update(old.prior.title(d["title"]) for d in study.read(old.history.OUT/p/"library.json"))
    assert len(tables)==144
    selected={}
    with zipfile.ZipFile(old.ZIP) as z:
        cases=list(csv.DictReader(io.StringIO(z.read(old.PREFIX+"data/pristine-unseen-tables.tsv").decode()),delimiter="\t"))
        meta={c:json.loads(z.read(old.PREFIX+c.replace("csv","page").replace(".page",".json")))
              for c in {r["context"] for r in cases}}
        for p in "AB":
            base=OUT/p; src=base/"tables";src.mkdir(exist_ok=True,parents=True)
            qs=[];docs=[];keys=[]
            for g in ("natural","quantity_wording"):
                n=0
                for r in sorted(cases,key=lambda a:order(p+"/"+g,a["id"])):
                    c=r["context"]; t=meta[c]["title"]; q=r["utterance"]; k=old.prior.title(t);phrase=old.prior.norm(q)
                    if c in tables or k in used or phrase in words or old.UNSUITABLE.search(t) or old.UNSUITABLE.search(q):continue
                    if g=="quantity_wording" and not old.QUANTITY.search(q):continue
                    uid=order("id",r["id"])[:16];doc=order("source",c)[:16];hashes={}
                    for ext in ("tsv","csv","html"):
                        raw=z.read(old.PREFIX+c.removesuffix("csv")+ext);(src/(doc+"."+ext)).write_bytes(raw)
                        hashes[ext]=old.history.select.digest(raw)
                    study.write_once(src/(doc+".metadata.json"),meta[c])
                    qs.append(dict(id=uid,document=doc,question=q,title=t,cohort=g,panel=p))
                    docs.append(dict(document=doc,title=t,context=c,sha256=hashes))
                    keys.append(dict(id=uid,releaseId=r["id"],answer=[old.decode(s) for s in r["targetValue"].split("|")]))
                    used.add(k);words.add(phrase);tables.add(c);n+=1
                    if n==8:break
                assert n==8
            for f,x in (("questions.json",qs),("documents.json",docs),("eval/answers.json",keys)):study.write_once(base/f,x)
            selected[p]={n:study.filehash(base/n) for n in ("questions.json","documents.json","eval/answers.json")}
    study.write_once(OUT/"selection-lock.json",dict(panels=selected,protocol=study.filehash(HERE/"protocol.md"),
                     code=study.filehash(Path(__file__)),previous=study.filehash(old.OUT/"selection-lock.json"),
                     priorAutomaticPromotion=False,models=study.native.MODELS,scope="known active table",
                     nativeWindows=[160,900],n=32,originalTableAndArticleOverlap=0,sourceRevision=old.COMMIT))


if __name__=="__main__":run()
