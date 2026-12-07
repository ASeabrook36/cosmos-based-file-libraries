"""Freeze the query-only planner, execute it against original source and ordinary text, then score."""
import hashlib
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from . import operation, packets, plan, select


def compact(doc, result):
    if result["answer"] is None:
        return f"Table {doc}. Calculation unavailable: {result['reason']}."
    cert=result["receipt"]
    expr=json.dumps(cert["expression"],ensure_ascii=False,separators=(",",":"))
    fields=cert["inputCells"]
    samples=", ".join(f"{k}={v}" for k,v in (fields[:2]+fields[-1:] if len(fields)>2 else fields))[:180]
    scope=f"{len(cert['inspectedRows'])}/{cert['sourceDataRows']} original data rows"
    return (f"Table {doc}. {expr}\nAnswer: {', '.join(result['answer'])}. Scanned {scope}; "
            f"{len(cert['matchingRows'])} matched. Receipt {result['receiptSHA256'][:20]}. "
            f"Source examples: {samples}")


def lightweight(result):
    return {k:result[k] for k in ("answer","certificate","reason")}


def freeze():
    root=select.OUT
    first=root/"reader-lock.json"
    items=[select.HERE/n for n in ("operation.py","plan.py","packets.py","run.py","protocol.md","test_operation.py")]
    items += [root/"selection-lock.json", root/"native-reserve.json",root/"blind-plans/schema.md",
              root/"blind-plans/plans-1.json",root/"blind-plans/plans-2.json"]
    study.write_once(first,dict(files={str(p.relative_to(study.ROOT)):study.filehash(p) for p in items},
        sourceScope="All 144 known-table comparisons share one expression. Automatic schema planner additionally uses "
                    "typed original column value lexicon for exact literals in the question in all arms. "
                    "Independent callers see only question, title, schema, first three rows. "
                    "Types and expressions may be wrong for the question even if full execution is reproducible.",
        ordinary="Named table title is indexed on every packet, four ranking methods on exact compact TSV and native row-labeled text. "
                 "Baselines always receive the identical typed expression as the full-table operation. "
                 "They have an optimistic inventory of visible complete cells and cannot inspect hidden values.",
        denominators="All 144, unfiltered 48, quantity-wording 96 and actual numeric gold subgroup after source closure. "
                     "The full proof and compact response are distinct; elapsed timings are local, not hosted model latency."))


def run():
    freeze()
    root=select.OUT
    external={}
    for i in (1,2):
        rows=study.read(root/"blind-plans"/f"plans-{i}.json")
        assert len(rows)==12 and len({r["id"] for r in rows})==12
        external.update((r["id"],dict(provider=f"reviewer{i}",**r)) for r in rows)
    assert len(external)==24
    with DenseEncoder(select.history.select.DATA/"wtq-original-vectors.sqlite") as enc:
        for panel in "AB":
            path=root/panel; target=path/"openings";target.mkdir(exist_ok=True);manifest={}
            for q in study.read(path/"questions.json"):
                uid,doc=q["id"],q["document"]; out=target/(uid+".json.gz")
                if out.exists():manifest[uid]=study.filehash(out);continue
                t=operation.Table.read(path/"tables"/(doc+".tsv"))
                started=perf_counter();planner=plan.Planner(t); index_ms=(perf_counter()-started)*1000
                started=perf_counter(); auto=planner.plan(q["question"]); plan_ms=(perf_counter()-started)*1000
                proposals={"automatic":auto}
                if uid in external:proposals["independent"]=external[uid]["plan"]
                start=perf_counter(); views=packets.ordinary(t,q["title"],q["question"],doc,enc)
                offline=time_info=(perf_counter()-start)*1000
                openings={k:dict(v,visibleCells=[list(a) for a in sorted(keys)]) for k,(keys,v) in views.items()}
                results={}
                for who,expression in proposals.items():
                    start=perf_counter(); full=operation.execute(t,expression); compute_ms=(perf_counter()-start)*1000
                    answer=compact(doc,full); full["visibleText"]=answer; full["wireTokens"]=tokens(answer)
                    full["argumentTokens"]=tokens(json.dumps(expression,ensure_ascii=False,separators=(",",":"))) if expression else 0
                    full["computeMs"]=compute_ms
                    if full["certificate"]:
                        assert full["receiptSHA256"]==operation.digest(full["receipt"])
                        for k,v in full["receipt"]["inputCells"]:
                            a,b=k[1:].split("C");assert t.rows[int(a)-2][int(b)-1]==v
                    seen={}
                    for arm,(visible,evidence) in views.items():
                        if "fits" in evidence and not evidence["fits"]:
                            seen[arm]=dict(answer=None,certificate=False,reason="original whole table exceeds cap",computeMs=0)
                            continue
                        begin=perf_counter()
                        result=operation.execute(t,expression,visible)
                        ms=(perf_counter()-begin)*1000
                        if evidence.get("fits") and arm.startswith("compact/"):
                            assert lightweight(result)==lightweight(full), (uid,arm)
                        seen[arm]=dict(**lightweight(result),computeMs=ms)
                    results[who]=dict(expression=expression,full=full,ordinary=seen)
                search.store(out,dict(id=uid,source=t.sha,columns=len(t.head),rows=len(t.rows),openings=openings,
                                    programs=results,planMs=plan_ms,lexiconIngestMs=index_ms,allBaselineBuildAndSearchMs=offline))
                manifest[uid]=study.filehash(out)
            study.write_once(target/"complete.json",dict(packets=manifest,reader=study.filehash(root/"reader-lock.json")))
            print(panel,len(manifest),"released question programs executed",flush=True)


if __name__=="__main__":run()
