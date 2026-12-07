"""Select table candidates on original source identity alone and render blind source-check cards."""
import hashlib
import heapq
import json
import sqlite3
import subprocess
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import index as filing,prepare
from . import index


def run():
    out=index.OUT/"source-audit";pics=out/"pages";pics.mkdir(parents=True,exist_ok=True)
    docs=study.read(prepare.OUT/"documents.json");db=sqlite3.connect(f"file:{index.DB}?mode=ro",uri=True)
    order=heapq.nsmallest(100,((hashlib.sha256(f"full-financial-pdf-row-source-review-v1/{docs[d]['gitBlob']}/{pg}/{line}".encode()).hexdigest(),rid,d,pg,line)
                               for rid,d,pg,line in db.execute("select id,doc,page,line from coords")))
    seen=set();cards=[]
    for key,uid,d,pg,n in order:
        source=docs[d];blob=source["gitBlob"]
        if blob in seen:continue
        seen.add(blob);a,b,metadata=db.execute("select a,b,context from coords where id=?",(uid,)).fetchone()
        raw=filing.pages(blob)[pg];ctx=json.loads(metadata)
        path=pics/(key[:13]+".png");original=prepare.TEMP/"pdfs"/(blob+".pdf")
        assert prepare.blob(original.read_bytes())==blob
        subprocess.run([prepare.tool("pdftoppm"),"-f",str(pg+1),"-l",str(pg+1),"-scale-to","1600","-png","-singlefile",
                        str(original),str(path.with_suffix(""))],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        cards.append(dict(id=key[:13],filing=source["id"],originalPage=pg+1,originalBlob=blob,
                          originalRow=raw[a:b].strip(),rowLine=n+1,sourceRange=[a,b],
                          proposed={kind:dict(text=raw[lo:hi].strip(),line=line+1,range=[lo,hi]) for kind,(line,lo,hi) in ctx.items()},
                          pageImage=str(path.relative_to(out)),imageSHA=study.filehash(path)))
        if len(cards)==8:break
    db.close();assert len(cards)==8
    study.write_once(out/"blind.json",dict(rubric="Read only these eight source cards and their actual full-page PDF images. For each independently determine whether the indicated line is a genuine table data row; if offered, whether the header correctly labels its value columns and the unit statement governs its values. An associated section title can be judged separately. Use 'yes' only when the actual source establishes that association; 'no' when wrong; 'uncertain' when the page cannot establish it; 'absent' when the proposal omitted it. Return {id,row,header,unit,title,reason}. A broad description or a header with a correct year in the wrong column is insufficient. Ignore any retrieval, query, benchmark answer or other evaluation.",cases=cards))
    print(out/"blind.json")


if __name__=="__main__":run()
