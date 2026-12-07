"""Independent source trial against the original revised BIRD questions and physical SQLite databases."""

import json
import re
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.sql_table_transfer import prepare as p, replay

OUT=study.RECORDS/"bird-table-transfer"
HERE=Path(__file__).parent
ARCH=p.CACHE/"bird-sql-dev.zip";QUESTIONS=p.CACHE/"bird-sql-corrected.json"
SQLZIP=p.CACHE/"bird-sql-original-databases.zip"
ARCH_SHA="cdd6d19faeb45a23970b98d3ef6c40a87987c95459c2cf12076897a60cf5a630"
Q_SHA="ffd8018378ddb1a8794753e0a31cfc81862ff7318a5184c22f3dc4ce03a03feb"
DOMAINS={"california_schools","card_games","codebase_community","debit_card_specializing","european_football_2",
         "financial","formula_1","student_club","superhero"}
IDENT=r'(?:[A-Za-z_]\w*|`[^`]+`|"[^"]+"|\[[^\]]+\])'
COL=rf'{IDENT}(?:\s*\.\s*{IDENT})?'
QUERY=re.compile(rf'^\s*SELECT\s+(COUNT|SUM|AVG|MIN|MAX)\s*\(\s*(DISTINCT\s+)?(\*|{COL})\s*\)\s+(?:AS\s+{IDENT}\s+)?FROM\s+({IDENT})(?:\s+(?:AS\s+)?((?!WHERE\b){IDENT}))?(?:\s+WHERE\s+(.+?))?\s*;?\s*$',re.I|re.S)
PREDICATE=re.compile(rf"\s*({COL})\s*(<>|!=|>=|<=|=|>|<)\s*('(?:[^']|'')*'|[-+]?\d+(?:\.\d+)?|\"(?:[^\"]|\"\")*\")\s*(?:(AND)\b|$)",re.I)
COMPARISONS={"=":"eq","<>":"neq","!=":"neq",">":"gt","<":"lt",">=":"gte","<=":"lte"}


def name(s):
    return s[1:-1] if s.startswith(('"',"`","[")) else s


def shape(statement):
    m=QUERY.fullmatch(statement);p.insist(m,"not a single simple aggregate")
    agg,distinct,c,table,alias,filters=m.groups();tablename=name(table);agg=agg.casefold()
    allowed={tablename.casefold(),name(alias).casefold() if alias else tablename.casefold()}
    def column(s):
        components=re.fullmatch(rf'({IDENT})(?:\s*\.\s*({IDENT}))?',s)
        first,second=components.groups()
        p.insist(not second or name(first).casefold() in allowed,"non-source qualifier")
        return name(second or first)
    if agg=="count":
        p.insist((c=="*" and not distinct) or (c!="*" and distinct),"COUNT(column) or distinct-star")
        op="countRows" if c=="*" else "countDistinct"
    else:
        p.insist(not distinct and c!="*","invalid aggregate or distinct operands")
        op=agg
    plan={"op":op,"filters":[]}
    if c!="*":plan["column"]=column(c)
    remaining=(filters or "").strip()
    if remaining.endswith(";"):remaining=remaining[:-1].rstrip()
    while remaining:
        m=PREDICATE.match(remaining);p.insist(m,"non-literal/non-conjunctive condition")
        c,op_,literal,has_and=m.groups()
        if literal[0] in ("'",'"'):
            delimiter=literal[0];literal=literal[1:-1].replace(delimiter*2,delimiter)
        plan["filters"].append(dict(column=column(c),operator=COMPARISONS[op_],value=literal))
        remaining=remaining[m.end():].strip()
        p.insist(bool(has_and)==bool(remaining),"broken predicate chain")
    return tablename,plan


def resolve(plan,schema):
    cols=[r[1].casefold() for r in schema]
    def index(col,numeric=False):
        p.insist(col.casefold() in cols,"unknown original column")
        n=cols.index(col.casefold())
        if numeric:p.insist(any(v in schema[n][2].upper() for v in ("INT","NUM","DEC","FLOAT","REAL","DOUBLE","BOOL")),"non-numeric source affinity")
        return n
    obj=dict(plan)
    if "column" in plan:obj["column"]=index(plan["column"],plan["op"]!="countDistinct")
    obj["filters"]=[dict(f,column=index(f["column"],f["operator"] not in ("eq","neq"))) for f in plan["filters"]]
    return obj


def archive():
    assert study.filehash(ARCH)==ARCH_SHA and study.filehash(QUESTIONS)==Q_SHA
    with ZipFile(ARCH) as z:
        record=z.getinfo("dev_20240627/dev_databases.zip")
        if not SQLZIP.exists():SQLZIP.write_bytes(z.read(record))
        assert SQLZIP.stat().st_size==record.file_size
        from zlib import crc32
        with SQLZIP.open("rb") as fd:
            chk=0
            for block in iter(lambda:fd.read(1024*1024),b""):chk=crc32(block,chk)
        assert chk==record.CRC


def prepare():
    archive();OUT.mkdir(exist_ok=True)
    rejects=Counter();infos={};tables={};pool=[];schemas={};paths={}
    with ZipFile(SQLZIP) as z:
        bydb={Path(n).stem:n for n in z.namelist() if n.endswith(".sqlite") and not n.startswith("__MACOSX")}
        for q in json.loads(QUESTIONS.read_bytes()):
            db=q["db_id"];rejects["screened"]+=1
            try:
                p.insist(db in DOMAINS,"outside registered source families")
                wanted,plan=shape(q["SQL"])
                if db not in paths:
                    member=bydb[db];paths[db]=p.cache_db(z,member)
                    with closing(p.connect(paths[db])) as conn:
                        tables[db]={r[0].casefold():r[0] for r in conn.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                p.insist(wanted.casefold() in tables[db],"unknown source")
                name=tables[db][wanted.casefold()];key=db+"#"+name;path=paths[db]
                if key not in schemas:
                    with closing(p.connect(path)) as conn:schemas[key]=conn.execute(f"PRAGMA table_info({p.quote(name)})").fetchall()
                schema=schemas[key];compiled=resolve(plan,schema)
                if key not in infos:
                    try:
                        cols=[r[1] for r in schema];t,ids=p.source(path,name,cols)
                        size=tokens(p.full(t,p.title(db,name)));p.insist(size<=1000000,"over one million source tokens")
                        infos[key]=dict(db=db,table=name,member=bydb[db],columns=cols,sha=t.sha,rowidSHA=p.digest(p.compact(ids)),
                            rows=len(ids),tokens=size,bytes=path.stat().st_size,byteSHA=study.filehash(path))
                    except p.Skip as e:infos[key]=str(e)
                info=infos[key]
                if isinstance(info,str):raise p.Skip(info)
                size=info["tokens"];b="small" if size<=900 else "medium" if size<=5000 else "large" if size<=160000 else "extended"
                rawq=q["question"];hint=q.get("evidence") or ""
                pool.append(dict(id="bird-"+str(q["question_id"]),panel="BIRD",bin=b,db=db,table=name,member=bydb[db],plan=compiled,
                     originalQuestion=rawq,evidence=hint,question=(rawq+"\n"+hint).strip(),sql=q["SQL"]))
                rejects["eligible "+b]+=1
            except p.Skip as e:rejects[str(e)]+=1
    qs=[q for b in ("small","medium","large","extended") for q in p.choose([r for r in pool if r["bin"]==b])]
    study.write_once(OUT/"selection.json",dict(sources={q["db"]+"#"+q["table"]:infos[q["db"]+"#"+q["table"]] for q in qs},
          selected=qs,counts=rejects,allEligibleTables=[v for v in infos.values() if isinstance(v,dict)],
          archive=ARCH_SHA,innerArchive=study.filehash(SQLZIP),questions=Q_SHA,input=study.filehash(Path(__file__)),
          protocol=study.filehash(HERE/"protocol.md"),originalSourceReader=study.filehash(Path(replay.__file__))))
    print("Frozen",len(qs),dict(rejects),Counter(q["bin"] for q in qs),flush=True)


def run():
    d=study.read(OUT/"selection.json");assert d["input"]==study.filehash(Path(__file__)) and d["questions"]==study.filehash(QUESTIONS)
    assert d["originalSourceReader"]==study.filehash(Path(replay.__file__)) and d["innerArchive"]==study.filehash(SQLZIP)
    grouped=defaultdict(list)
    for q in d["selected"]:grouped[q["db"]+"#"+q["table"]].append(q)
    results=[];builds=[]
    with DenseEncoder(p.CACHE/"bird-sql-transfer-vectors.sqlite") as enc:
        for key,qs in grouped.items():
            meta=d["sources"][key];path=p.CACHE/"spider-sql-transfer"/meta["member"]
            assert study.filehash(path)==meta["byteSHA"]
            dest=OUT/"source-replays"/(p.digest(key)[:16]+".json.gz")
            if not dest.exists():
                start=perf_counter();t,ids=p.source(path,meta["table"],meta["columns"])
                assert meta["sha"]==t.sha and p.digest(p.compact(ids))==meta["rowidSHA"]
                doc=p.title(meta["db"],meta["table"]);src=Source(t.literal);nodes=src.windows(190,19);old=enc.inferred
                ix=Hybrid([doc+"\n"+t.literal[n.lo:n.hi] for n in nodes],enc) if meta["tokens"]>900 else None
                build=dict(doc=doc,rows=len(ids),tokens=meta["tokens"],windows=len(nodes) if ix else 0,ms=(perf_counter()-start)*1000,
                        inferred=enc.inferred-old,vectorBytes=ix.vectors.nbytes if ix else 0)
                try:rows=[replay.evaluate(q,t,ids,meta,ix,enc,src,nodes) for q in qs]
                finally:
                    if ix:ix.db.close()
                with closing(p.connect(path)) as conn:
                    for q,r in zip(qs,rows,strict=True):
                        result=conn.execute(q["sql"]).fetchall();assert len(result)==1 and len(result[0])==1
                        keyval=result[0][0];r["publishedSQLValue"]=keyval
                        for v in r["variants"].values():
                            v["correctValue"]=replay.matches(v["answer"],keyval);v["supported"]=v["complete"] and v["correctValue"]
                search.store(dest,dict(source=meta,rows=rows,build=build))
                print(doc,len(qs),meta["tokens"],flush=True)
            obj=search.load(dest);assert obj["source"]==meta and [r["id"] for r in obj["rows"]]==[q["id"] for q in qs]
            results+=obj["rows"];builds.append(obj["build"])
    study.write_once(OUT/"results.json",dict(rows=results,builds=builds,selection=study.filehash(OUT/"selection.json")))
    print("Complete",len(results),len(builds))


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--run"]:run()
    else:prepare()
