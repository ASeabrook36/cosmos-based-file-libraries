"""Allow COUNT(column) only when the immutable source's complete null inventory proves equivalence."""

import json
import re
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_table_transfer import prepare as p

from . import run as bird

OUT=study.RECORDS/"bird-table-nonnull"


def selection():
    bird.archive();OUT.mkdir(exist_ok=True)
    primary=study.read(bird.OUT/"selection.json")
    duplicate={q["id"] for q in primary["selected"]}
    counts=Counter();infos={};meta_schemas={};paths={};candidates=[];tables={};nulls={}
    raw=json.loads(bird.QUESTIONS.read_bytes())
    with ZipFile(bird.SQLZIP) as z:
        bydb={Path(n).stem:n for n in z.namelist() if n.endswith(".sqlite") and not n.startswith("__MACOSX")}
        for q in raw:
            db=q["db_id"]
            if db not in bird.DOMAINS:continue
            try:bird.shape(q["SQL"])
            except p.Skip as e:
                if str(e)!="COUNT(column) or distinct-star":continue
            else:continue
            counts["screened"]+=1
            try:
                m=bird.QUERY.fullmatch(q["SQL"]);p.insist(m and not m[2] and m[3]!="*","distinct-star")
                rewritten=q["SQL"][:m.start(3)]+"*"+q["SQL"][m.end(3):]
                rawcol=m[3];match=re.fullmatch(rf"({bird.IDENT})(?:\s*\.\s*({bird.IDENT}))?",rawcol)
                first,second=match.groups()
                p.insist(not second or bird.name(first).casefold() in {bird.name(m[4]).casefold(),bird.name(m[5] or m[4]).casefold()},"other source qualifier")
                col=bird.name(second or first)
                wanted,plan=bird.shape(rewritten)
                if db not in paths:
                    paths[db]=p.cache_db(z,bydb[db])
                    with closing(p.connect(paths[db])) as conn:
                        tables[db]={r[0].casefold():r[0] for r in conn.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                p.insist(wanted.casefold() in tables[db],"unknown source");name=tables[db][wanted.casefold()]
                key=db+"#"+name;path=paths[db]
                if key not in meta_schemas:
                    with closing(p.connect(path)) as conn:
                        schema=conn.execute(f"PRAGMA table_info({p.quote(name)})").fetchall();meta_schemas[key]=schema
                        expressions=", ".join(f"sum({p.quote(c[1])} IS NULL)" for c in schema)
                        inv=conn.execute(f"SELECT {expressions} FROM {p.quote(name)}").fetchone()
                        nulls[key]={c[1]:n for c,n in zip(schema,inv,strict=True)}
                schema=meta_schemas[key];lookup={k.casefold():k for k in nulls[key]}
                p.insist(col.casefold() in lookup,"unknown counted column")
                counted=lookup[col.casefold()]
                p.insist(nulls[key][counted]==0,"counted column contains SQL NULL or empty table")
                compiled=bird.resolve(plan,schema)
                if key not in infos:
                    try:
                        cols=[x[1] for x in schema];tab,ids=p.source(path,name,cols);size=tokens(p.full(tab,p.title(db,name)))
                        p.insist(size<=1000000,"over one million source tokens")
                        infos[key]=dict(db=db,table=name,member=bydb[db],columns=cols,sha=tab.sha,rowidSHA=p.digest(p.compact(ids)),
                            rows=len(ids),tokens=size,bytes=path.stat().st_size,byteSHA=study.filehash(path),nullByColumn=nulls[key])
                    except p.Skip as e:infos[key]=str(e)
                info=infos[key]
                if isinstance(info,str):raise p.Skip(info)
                size=info["tokens"];b="small" if size<=900 else "medium" if size<=5000 else "large" if size<=160000 else "extended"
                uid="bird-"+str(q["question_id"]);assert uid not in duplicate
                hint=q.get("evidence") or "";rawq=q["question"]
                candidates.append(dict(id=uid,panel="BIRD-nonnull",bin=b,db=db,table=name,member=bydb[db],plan=compiled,
                    originalQuestion=rawq,evidence=hint,question=(rawq+"\n"+hint).strip(),sql=q["SQL"],verifiedNonNullColumn=counted))
                counts["eligible "+b]+=1
            except p.Skip as e:counts[str(e)]+=1
    assert counts["screened"]==primary["counts"]["COUNT(column) or distinct-star"]
    selected=[q for b in ("small","medium","large","extended") for q in p.choose([q for q in candidates if q["bin"]==b])]
    study.write_once(OUT/"selection.json",dict(input=study.filehash(Path(bird.__file__)),adapter=study.filehash(Path(__file__)),
         protocol=study.filehash(bird.HERE/"nonnull.md"),originalSourceReader=primary["originalSourceReader"],archive=bird.ARCH_SHA,
         questions=bird.Q_SHA,innerArchive=primary["innerArchive"],counts=counts,selected=selected,
         sources={q["db"]+"#"+q["table"]:infos[q["db"]+"#"+q["table"]] for q in selected},nullCounts=nulls,
         allEligibleTables=[v for v in infos.values() if isinstance(v,dict)]))
    print("Frozen",len(selected),counts,Counter(q["bin"] for q in selected),flush=True)


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--run"]:
        assert study.read(OUT/"selection.json")["adapter"]==study.filehash(Path(__file__))
        with patch.object(bird,"OUT",OUT):bird.run()
    else:selection()
