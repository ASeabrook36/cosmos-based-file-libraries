"""Execute the same publisher operation on full original source and exact bounded ordinary packets."""

import json
import math
import re
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops.service import short
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.verified_table_ops import operation

from . import prepare as p


def visible(t, spans):
    pieces = []
    for i, j in sorted(spans):
        if pieces and i <= pieces[-1][1]:
            pieces[-1] = pieces[-1][0], max(j, pieces[-1][1])
        else:
            pieces.append((i, j))
    starts = [a for a, _ in pieces]
    cells = set()
    for key, (a, b) in t.spans.items():
        k = bisect_right(starts, a) - 1
        if k >= 0 and b <= pieces[k][1] and key[0]:
            cells.add(key)
    return cells


def rank(ix, question, enc):
    vector = enc.encode([question], cache=False)[0]
    scores = ix.scores(question, vector)
    order = []
    for n in np.argsort(-scores, kind="stable").tolist():
        order.append(n)
        adjacent = [x for x in (n - 1, n + 1) if 0 <= x < len(scores)]
        if adjacent:
            order.append(max(adjacent, key=lambda x: scores[x]))
    return list(dict.fromkeys(order))


def ordinary(src, nodes, ranked, table, doc, cap, fits):
    packet = Packet(src, doc, cap)
    if fits:
        text = p.full(table, doc)
        return text, [(0, len(table.literal))], None
    packet.parts = [p.prefix(table, doc)]
    packet.used = tokens(packet.parts[0])
    for i in ranked:
        if cap - packet.used < 15:
            break
        if not packet.full(nodes[i], nodes[i]):
            packet.crop(nodes[i], nodes[i])
    text = "\n\n".join(packet.parts)
    assert text == "\n\n".join([p.prefix(table, doc), *[packet.card(a, b) for a, b in packet.spans]])
    return text, packet.spans, visible(table, packet.spans)


def projected(t, doc, plan):
    cols = sorted({f["column"] for f in plan["filters"]} | ({plan["column"]} if "column" in plan else set()))
    if not cols:
        return p.prefix(t, doc), set()
    rows = []
    for r in range(1 + len(t.rows)):
        cells = [t.literal[slice(*t.spans[r,c])] for c in cols]
        rows.append("\t".join(cells))
    text = p.prefix(t, doc) + "\n[" + doc + ":L1-L" + str(len(rows)) + ";columns=" + ",".join(str(c+1) for c in cols) + "]\n" + "\n".join(rows)
    return text, {(r,c) for r in range(1,len(rows)) for c in cols}


def audited(t, plan, cells, source, rowids, known_count=False):
    result = operation.execute(t, plan, cells)
    if known_count and plan["op"] == "countRows" and not plan["filters"]:
        return dict(answer=[str(len(t.rows))], complete=True, reason="verified source row inventory", receiptSHA=source["rowidSHA"])
    receipt = result.get("receipt")
    if receipt:
        assert result["receiptSHA256"] == operation.digest(receipt) and receipt["tableSHA256"] == t.sha
        for at, v in receipt["inputCells"]:
            m = re.fullmatch(r"R(\d+)C(\d+)", at)
            r, c = int(m[1])-1, int(m[2])-1
            original = json.loads(t.literal[slice(*t.spans[r,c])])
            assert ("" if original is None else str(original)) == v and rowids[r-1] is not None
        for r in receipt["inspectedRows"]:
            assert rowids[r-2] is not None
        if result["certificate"]:
            assert receipt["inspectedRows"] == list(range(2,2+len(t.rows)))
    return dict(answer=result["answer"],complete=result["certificate"],reason=result["reason"],
                receiptSHA=result.get("receiptSHA256"),receiptBytes=len(p.compact(receipt).encode()) if receipt else 0,
                modelText=short(t,plan,result,160))


def evaluate(q, t, ids, source, idx, enc, src, nodes):
    doc = p.title(q["db"], q["table"])
    start = perf_counter()
    ranked = rank(idx, q["question"], enc) if idx else []
    rankms = (perf_counter()-start)*1000 if idx else 0
    start = perf_counter()
    complete = audited(t,q["plan"],None,source,ids)
    times = (perf_counter()-start)*1000
    variants = {"full":dict(**complete, tokens=tokens(complete["modelText"])+tokens(p.prefix(t,doc)), ms=times)}
    projection, pcells = projected(t,doc,q["plan"])
    for cap in (900,5000):
        start = perf_counter()
        fits = source["tokens"]<=cap
        text, spans, cells = ordinary(src,nodes,ranked,t,doc,cap,fits)
        nt = tokens(text)
        assert nt <= cap
        readms = (perf_counter()-start)*1000 + (0 if fits else rankms)
        ordinary_result = audited(t,q["plan"],cells,source,ids,True)
        variants["ordinary"+str(cap)] = dict(**ordinary_result, tokens=nt, ms=readms, ranges=spans, packetSHA=p.digest(text),whole=fits)
        if tokens(projection)<=cap:
            result=audited(t,q["plan"],pcells,source,ids,True)
            # When both expose a complete source, use the shorter complete view.
            if (not ordinary_result["complete"]) or tokens(projection)<nt:
                variants["projected"+str(cap)] = dict(**result,tokens=tokens(projection),route="typed columns")
                continue
        variants["projected"+str(cap)] = dict(**ordinary_result,tokens=nt,route="ordinary")
    return dict(id=q["id"], panel=q["panel"],bin=q["bin"],db=q["db"],table=q["table"], op=q["plan"]["op"],
                filtered=bool(q["plan"]["filters"]), originalSHA=source["byteSHA"],tableSHA=t.sha,rankMs=rankms,variants=variants)


def matches(answers, key):
    if not answers or len(answers)!=1 or key is None:
        return False
    try:
        return math.isclose(float(answers[0]),float(key),rel_tol=1e-8,abs_tol=1e-8)
    except (TypeError,ValueError,OverflowError):
        return str(answers[0])==str(key)


def run():
    plan=study.read(p.OUT/"selection.json")
    assert study.filehash(p.ARCHIVE)==p.SHA and study.filehash(Path(p.__file__))==plan["eligibilitySource"]
    inputs=[Path(__file__),Path(operation.__file__),p.HERE/"protocol.md",p.OUT/"selection.json"]
    study.write_once(p.OUT/"replay-lock.json",{str(v.relative_to(study.ROOT)):study.filehash(v) for v in inputs})
    groups=defaultdict(list)
    for q in plan["selected"]:
        groups[q["member"]+"#"+q["table"]].append(q)
    results=[];builds=[]
    dbcache=p.CACHE/"spider-query-transfer-vectors.sqlite"
    with ZipFile(p.ARCHIVE) as z,DenseEncoder(dbcache) as enc:
        for key,group in groups.items():
            meta=plan["sources"][key];path=p.cache_db(z,meta["member"])
            dest=p.OUT/"source-replays"/(p.digest(key)[:16]+".json.gz")
            if dest.exists():
                record=search.load(dest)
                assert record["source"]==meta and [r["id"] for r in record["rows"]]==[q["id"] for q in group]
            else:
                start=perf_counter()
                t, rowids=p.source(path,meta["table"],meta["columns"])
                assert t.sha==meta["sha"] and p.digest(p.compact(rowids))==meta["rowidSHA"]
                doc=p.title(meta["db"],meta["table"]);src=Source(t.literal)
                nodes=src.windows(190,19);prior=enc.inferred
                ix=Hybrid([doc+"\n"+t.literal[n.lo:n.hi] for n in nodes],enc) if meta["tokens"]>900 else None
                buildms=(perf_counter()-start)*1000
                index=dict(doc=doc,rows=meta["rows"],tokens=meta["tokens"],windows=len(nodes) if ix else 0,
                           inferred=enc.inferred-prior,ms=buildms,vectorBytes=ix.vectors.nbytes if ix else 0)
                try:
                    rows=[evaluate(q,t,rowids,meta,ix,enc,src,nodes) for q in group]
                finally:
                    if ix:ix.db.close()
                with closing(p.connect(path)) as db:
                    for q, row in zip(group,rows,strict=True):
                        raw=db.execute(q["sql"]).fetchall()
                        assert len(raw)==1 and len(raw[0])==1
                        row["publishedSQLValue"]=raw[0][0]
                        for v in row["variants"].values():
                            v["correctValue"]=matches(v["answer"],raw[0][0])
                            v["supported"]=v["complete"] and v["correctValue"]
                record=dict(source=meta,build=index,rows=rows);search.store(dest,record)
                print(doc,meta["rows"],meta["tokens"],len(rows),flush=True)
            results.extend(record["rows"]);builds.append(record["build"])
    study.write_once(p.OUT/"results.json",dict(rows=results,builds=builds,lock=study.filehash(p.OUT/"replay-lock.json")))
    print("Complete",len(results),len(builds))


if __name__ == "__main__":
    run()
