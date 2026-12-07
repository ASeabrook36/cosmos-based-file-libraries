"""Run the source-only subscription trial, with a separate plan and paid-in-quota actual answer turn."""

import argparse
import fcntl
import json
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import answers, planning, service
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.published_pdf.strict_completion import source_only
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import operation

from . import prepare as p
from . import replay

OUT = study.RECORDS / "sql-large-table-native"


def select():
    raw=study.read(p.OUT/"selection.json")["selected"]
    large=[q for q in raw if q["bin"]=="large"]
    test=[q for q in large if q["panel"]=="test"]
    return test + p.choose([q for q in large if q["panel"]!="test"])[:24-len(test)]


def preview(table, doc):
    text="[T] "+p.prefix(table,doc)+"\n"+", ".join(f"{c}={v}" for c,v in enumerate(table.head))
    if tokens(text)>239:
        text="[T] "+p.prefix(table,doc)
    for i in range(min(3,len(table.rows))):
        line=table.literal.splitlines()[i+1]
        proposal=text+f"\nR{i+2}: "+line
        if tokens(proposal)>240:
            break
        text=proposal
    assert tokens(text)<=240
    return text


def freeze():
    OUT.mkdir(exist_ok=True)
    files=[p.HERE/"native_protocol.md",Path(__file__),p.OUT/"selection.json",p.OUT/"replay-lock.json",
           Path(planning.__file__),Path(answers.__file__),Path(operation.__file__),Path(service.__file__)]
    qs=select();assert len(qs)==24 and len({q["id"] for q in qs})==24
    study.write_once(OUT/"design.json",dict(files={str(f.relative_to(study.ROOT)):study.filehash(f) for f in files},
        ids=[q["id"] for q in qs],models=study.native.MODELS,guard=90,workers=1,planSchema=planning.SCHEMA,
        planRules=planning.RULES,answerInstructions=answers.INSTRUCTION,answerSchema=answers.ANSWER))


def opening(table, doc, v):
    src=Source(table.literal)
    pkt=Packet(src,doc,5000)
    text="\n\n".join([p.prefix(table,doc),*[pkt.card(a,b) for a,b in v["ranges"]]])
    assert tokens(text)==v["tokens"] and p.digest(text)==v["packetSHA"]
    return text


def run():
    freeze()
    src=study.read(p.OUT/"selection.json")
    records=study.read(p.OUT/"results.json")
    data={r["id"]:r for r in records["rows"]}
    gains=[r for r in data.values() if r["bin"]=="large" and r["variants"]["full"]["supported"] and not r["variants"]["ordinary5000"]["supported"]]
    losses=[r for r in data.values() if r["bin"]=="large" and r["variants"]["ordinary5000"]["supported"] and not r["variants"]["full"]["supported"]]
    assert len(gains)-len(losses)>=6 and len({r["db"] for r in gains})>=3,"Source gate failed"
    study.write_once(OUT/"activation.json",dict(gains=len(gains),losses=len(losses),databases=sorted({r["db"] for r in gains}),
          source=study.filehash(p.OUT/"results.json"),design=study.filehash(OUT/"design.json")))
    rows=[]
    with (OUT/"worker.lock").open("a") as lock,study.context(OUT,OUT.name),source_only(OUT):
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert study.native.live.USAGE_CEILING==90
        study.native.preflight()
        for q in sorted(select(),key=lambda x:p.order("native-order/"+x["id"])):
            uid=q["id"];doc=p.title(q["db"],q["table"])
            meta=src["sources"][q["member"]+"#"+q["table"]]
            path=p.CACHE/"spider-sql-transfer"/q["member"]
            assert study.filehash(path)==meta["byteSHA"]
            tab,ids=p.source(path,q["table"],meta["columns"])
            assert tab.sha==meta["sha"] and p.digest(p.compact(ids))==meta["rowidSHA"]
            prev=preview(tab,doc)
            text={k:opening(tab,doc,data[uid]["variants"][k]) for k in ("ordinary900","ordinary5000")}
            for tier in sorted(study.native.MODELS,key=lambda t:p.order("tier/"+uid+t)):
                model=study.native.MODELS[tier]
                body=f"{planning.RULES}\n\nQuestion\n{q['question']}\n\nActive source preview\n{prev}"
                plan_label="plan/"+tier+"/"+uid
                s=study.native.session(plan_label,body,planning.SCHEMA,model,True)
                expression=planning.args(s["decision"])
                begin=perf_counter()
                result=operation.execute(tab,expression)
                ms=(perf_counter()-begin)*1000
                used=bool(result["certificate"])
                view=service.short(tab,expression,result,160) if used else text["ordinary900"]
                for arm in sorted(("typed","ordinary900","ordinary5000"),key=lambda a:p.order("arm/"+uid+tier+a)):
                    evidence=view if arm=="typed" else text[arm]
                    choice={"expression":expression} if arm=="typed" and used else None
                    body=answers.prompt(dict(title=doc,question=q["question"]),{"text":evidence},choice)
                    label="answer/"+tier+"/"+p.digest(body)[:32]
                    a=study.native.session(label,body,answers.ANSWER,model,True)
                    data_row=dict(id=uid,tier=tier,arm=arm,db=q["db"],table=q["table"],plan=expression if arm=="typed" else None,
                        planReceipt=plan_label if arm=="typed" else None,answerReceipt=label,decision=a["decision"],
                        sourceSHA=meta["byteSHA"],projectionSHA=tab.sha,sourceTextSHA=p.digest(evidence),
                        sourceTokens=tokens(evidence),previewTokens=tokens(prev) if arm=="typed" else 0,
                        operationMs=ms if arm=="typed" else 0,usedCalculation=arm=="typed" and used,
                        calcAnswer=result["answer"] if arm=="typed" else None,receiptSHA=result.get("receiptSHA256") if arm=="typed" else None)
                    out=OUT/"decisions"/tier/uid/(arm+".json")
                    # Preserve first physical execution timings when resuming existing receipts.
                    if out.exists():data_row["operationMs"]=study.read(out)["operationMs"]
                    study.write_once(out,data_row);rows.append(data_row)
                print("Completed",uid,tier,flush=True)
        study.write_once(OUT/"answers.json",rows)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run",action="store_true")
    if cli.parse_args().run:run()
    else:freeze()
