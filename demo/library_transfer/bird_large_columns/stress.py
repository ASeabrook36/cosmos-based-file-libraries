"""Stream very large originals, compile bounded original cell histograms, and compare certified COUNTs."""

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import perf_counter
import json

from demo.library_transfer.bird_table_transfer import nonnull, run as bird
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sql_table_transfer import prepare as p, replay
from demo.library_transfer.verified_table_ops import operation

OUT=study.RECORDS/"bird-large-counts";HERE=Path(__file__).parent


def table_path(db):
    return p.CACHE/"spider-sql-transfer"/"dev_databases"/db/(db+".sqlite")


def select():
    early=study.read(nonnull.OUT/"selection.json");past={q["id"] for q in early["selected"]}
    OUT.mkdir(exist_ok=True);pool=[];meta={};stats=Counter()
    for q in json.loads(bird.QUESTIONS.read_bytes()):
        db=q["db_id"];path=table_path(db)
        if db not in bird.DOMAINS or not path.exists():continue
        try:bird.shape(q["SQL"])
        except p.Skip as e:
            if str(e)!="COUNT(column) or distinct-star":continue
        else:continue
        try:
            m=bird.QUERY.fullmatch(q["SQL"]);p.insist(m and not m[2] and m[3]!="*","distinct-star")
            wanted,plan=bird.shape(q["SQL"][:m.start(3)]+"*"+q["SQL"][m.end(3):])
            with closing(p.connect(path)) as cx:
                names={r[0].casefold():r[0] for r in cx.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
                p.insist(wanted.casefold() in names,"unknown table")
                name=names[wanted.casefold()];key=db+"#"+name
                if key not in early["nullCounts"]:continue
                schema=cx.execute(f"PRAGMA table_info({p.quote(name)})").fetchall()
                cols=[r[1] for r in schema];lower=[c.casefold() for c in cols]
                counted=bird.name(m[3].split(".")[-1].strip())
                p.insist(counted.casefold() in lower,"unknown counted column")
                counted=cols[lower.index(counted.casefold())]
                p.insist(early["nullCounts"][key][counted]==0,"counted column has NULL")
                plan=bird.resolve(plan,schema)
                n=cx.execute(f"SELECT count(*) FROM {p.quote(name)}").fetchone()[0]
                if len(cols)<=32 and n<=25000:continue
                stats["structural candidates"]+=1
                p.insist(len(cols)<=128 and 0<n<=250000 and "rowid" not in lower,"physical caps")
                used=sorted({f["column"] for f in plan["filters"]})
                for c in used:
                    size=cx.execute(f"SELECT sum(length(CAST({p.quote(cols[c])} AS BLOB))) FROM {p.quote(name)}").fetchone()[0] or 0
                    p.insist(size<=50*1024*1024,"over 50 MiB of predicate column")
                metadata=dict(db=db,table=name,rows=n,columns=cols,bytes=path.stat().st_size,revision=study.filehash(path))
                if key in meta:assert meta[key]==metadata
                else:meta[key]=metadata
                uid="bird-"+str(q["question_id"]);assert uid not in past
                pool.append(dict(id=uid,db=db,table=name,plan=plan,sql=q["SQL"],question=q["question"],counted=counted))
                stats["eligible"]+=1
        except p.Skip as exc:stats[str(exc)]+=1
    selected=p.choose(pool)
    study.write_once(OUT/"selection.json",dict(source=study.filehash(Path(__file__)),protocol=study.filehash(HERE/"protocol.md"),
        previous=study.filehash(nonnull.OUT/"selection.json"),counts=stats,selected=selected,
        tables={q["db"]+"#"+q["table"]:meta[q["db"]+"#"+q["table"]] for q in selected}))
    print("Frozen",len(selected),"across",len(set(q["db"] for q in selected)),dict(stats),flush=True)


def typed_value(value):
    return "" if value is None else str(value)


def inventory(meta, path):
    started=perf_counter()
    fields=[Counter() for _ in meta["columns"]]; rowids=[]; n=0
    nulls=[0]*len(fields)
    with closing(p.connect(path)) as cx:
        for row in cx.execute(f"SELECT rowid,* FROM {p.quote(meta['table'])} ORDER BY rowid"):
            rowids.append(row[0]);n+=1
            for i,v in enumerate(row[1:]):
                nulls[i]+=v is None
                field=fields[i]
                if field is None:continue
                if isinstance(v,bytes):
                    fields[i]=None;continue
                field[p.compact(v)]+=1
                if len(field)>256:fields[i]=None
    assert n==meta["rows"]==len(set(rowids))
    card=dict(revision=meta["revision"],table=meta["table"],rows=n,rowidSHA=p.digest(p.compact(rowids)),
        nullCounts=nulls,maxDistinct=256,counts=[dict(sorted(d.items())) if d is not None else None for d in fields])
    return card,(perf_counter()-started)*1000


def run_one(meta,q,inventory_):
    filters=q["plan"]["filters"];cols=sorted({f["column"] for f in filters});names=meta["columns"]
    assert inventory_["nullCounts"][names.index(q["counted"])]==0
    path=table_path(q["db"]);doc=p.title(q["db"],q["table"])
    start=perf_counter();projection=", ".join(p.quote(names[c]) for c in cols)
    sql="SELECT rowid"+(", "+projection if projection else "")+" FROM "+p.quote(q["table"])+" ORDER BY rowid"
    positives=[];negatives=[];originalids=[];seqhash=__import__("hashlib").sha256()
    with closing(p.connect(path)) as cx:
        for r in cx.execute(sql):
            originalids.append(r[0])
            matches=all(operation.matches(typed_value(r[1+cols.index(f["column"])]),f) for f in filters)
            seqhash.update((p.compact(list(r))+"\n").encode())
            if cols:(positives if matches else negatives).append(r)
        gold=cx.execute(q["sql"]).fetchall()
    assert len(originalids)==meta["rows"] and p.digest(p.compact(originalids))==inventory_["rowidSHA"]
    assert len(gold)==len(gold[0])==1
    actual=(len(positives) if cols else len(originalids));ms=(perf_counter()-start)*1000
    start=perf_counter();reason=None;hashed=None
    if not cols:hist=meta["rows"]
    elif len(cols)!=1:hist=None;reason="multiple predicate columns need joint evidence"
    elif (counts:=inventory_["counts"][cols[0]]) is None:hist=None;reason="source column exceeds bounded inventory"
    else:
        hashed=p.digest(p.compact(counts))
        hist=sum(n for literal,n in counts.items() if all(operation.matches(typed_value(json.loads(literal)),f) for f in filters))
        assert hist==actual
    histms=(perf_counter()-start)*1000
    header=f"[{doc}] {len(originalids)} original rows. Counted column {q['counted']} is verified non-null; predicate columns "+p.compact([names[c] for c in cols])
    answertext=lambda n:header+f"\n[C] {p.compact(q['plan'])} = {n}. Receipt "+seqhash.hexdigest()[:16]+"."
    views={}
    for cap in (900,5000):
        chunks=[header];selected=0;hit=0;budget=tokens(header)
        if cols:
            for good,arr in ((True,positives),(False,negatives)):
                for row in arr:
                    text=str(row[0])+"\t"+"\t".join(p.compact(v) for v in row[1:])
                    addition=tokens("\n"+text)
                    if budget+addition>cap:break
                    chunks.append(text);budget+=addition;selected+=1;hit+=good
                else:continue
                break
        rendered="\n".join(chunks);nt=tokens(rendered)
        assert nt<=cap
        a=hit if cols else meta["rows"];complete=not cols or selected==meta["rows"]
        views[str(cap)]=dict(value=a,correct=replay.matches([a],gold[0][0]),complete=complete,
              supported=complete and replay.matches([a],gold[0][0]),tokens=nt,originalRowsShown=selected,sourceSHA=p.digest(rendered))
    return dict(id=q["id"],db=q["db"],table=q["table"],sourceRows=meta["rows"],sqlValue=gold[0][0],full=actual,
           fullCorrect=replay.matches([actual],gold[0][0]),fullTokens=tokens(answertext(actual)),hist=hist,reason=reason,
           histCorrect=hist is not None and replay.matches([hist],gold[0][0]),histMs=histms,fullMs=ms,views=views,
           rowidSHA=inventory_["rowidSHA"],predicateStreamSHA=seqhash.hexdigest(),histogramSHA=hashed)


def run():
    design=study.read(OUT/"selection.json")
    assert design["source"]==study.filehash(Path(__file__)) and study.filehash(bird.QUESTIONS)==bird.Q_SHA
    cards={};rows=[]
    for key,meta in design["tables"].items():
        path=table_path(meta["db"]);assert study.filehash(path)==meta["revision"]
        card,ms=inventory(meta,path);name=p.digest(key)[:16]
        study.write_once(OUT/"source-inventories"/(name+".json"),card)
        cards[key]=dict(source=meta["revision"],handle=name,hash=study.filehash(OUT/"source-inventories"/(name+".json")),
           bytes=len(p.compact(card).encode()),ms=ms,columns=len(card["counts"]),eligibleColumns=sum(d is not None for d in card["counts"]))
        for q in design["selected"]:
            if q["db"]+"#"+q["table"]==key:rows.append(run_one(meta,q,card))
        print(key,meta["rows"],flush=True)
    study.write_once(OUT/"results.json",dict(rows=rows,builds=cards,design=study.filehash(OUT/"selection.json")))
    print("Complete",len(rows))


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--run"]:run()
    else:select()
