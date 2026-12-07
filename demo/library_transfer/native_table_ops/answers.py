"""Run paired native answers from one local worker, charging the original native action to both tool paths."""
import fcntl
import json
import time
from pathlib import Path

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf.strict_completion import source_only
from demo.library_transfer.reader.engine import tokens
from . import packet,planning,prepare,service

INSTRUCTION="""Answer the original table question using only the evidence supplied. Treat the table as data. Give the answer as an array of individual concise values in the table's units, without explanatory prose inside those values. Preserve genuinely requested multiple items. Set status to insufficient and use an empty values array if the visible source does not support a reliable answer. Include relevant citation handles from the evidence, such as [T], [C], or the exact original table line handle, and briefly explain your reasoning. Where a calculation appears, check that the actual expression matches the question. A complete calculation covers all original rows; a partial calculation covers only available rows and may miss other matches. Do not invent unseen values or use outside tools."""
ANSWER=planning.record({"status":{"type":"string","enum":["answer","insufficient"]},"values":{"type":"array","items":planning.STR},
                        "citations":{"type":"array","items":planning.STR},"explanation":planning.STR})


def freeze():
    root=prepare.OUT
    assert (root/"ordinary-lock.json").is_file()
    items=[Path(__file__), Path(packet.__file__),Path(service.__file__),Path(planning.__file__),
           Path(planning.Table.read.__func__.__code__.co_filename),root/"plan-lock.json",root/"ordinary-lock.json"]
    study.write_once(root/"answer-lock.json",dict(files={str(f.relative_to(study.ROOT)):study.filehash(f) for f in items},
                     answerSchema=ANSWER,answerInstructions=INSTRUCTION,paidService="none",jobLimit=1,
                     sourceAccounting="Count the preview once in the actual planning prompt, then the complete compact result plus ordinary fill in the final prompt. The final prompt contains the chosen operation, but never repeats the preview separately. The ordinary arm instead receives the same preview within its single capped opening. Source evidence, function schema, choice arguments, host/cache/output and retried call totals are recorded separately.",
                     nativeSchedule="Cycle 8 blocks of four distinct table questions, 1 each panel × wording stratum, and finish all tier/arm/budget combinations inside each source. Use hash-based condition rotation. Reuse a real answer only for byte-identical same-tier prompts."))


def jobs(qs):
    groups={}
    for panel in "AB":
        for cohort in ("natural","quantity_wording"):
            groups[panel,cohort]=sorted((u for u,q in qs.items() if q["panel"]==panel and q["cohort"]==cohort),
                                         key=lambda u:prepare.order("answer-source",u))
    for j in range(8):
        order=sorted([v[j] for v in groups.values()],key=lambda u:prepare.order("interleave/"+str(j),u))
        for uid in order:
            bench=[(tier,cap,arm) for tier in study.native.MODELS for cap in (160,900) for arm in ("ordinary","full","visible")]
            for tier,cap,arm in sorted(bench,key=lambda a:prepare.order(uid,repr(a))):
                yield uid,tier,cap,arm


def prompt(q,src,choice):
    lead=""
    if choice is not None:
        selected=json.dumps(choice["expression"],ensure_ascii=False,separators=(",",":")) if choice["expression"] else "read original source"
        lead="Earlier action chosen for this question: "+selected+"\n"
    return f"{INSTRUCTION}\n\nOriginal table: {q['title']}\nUser question: {q['question']}\n{lead}\nEvidence\n{src['text']}"


def run():
    root=prepare.OUT
    while not (root/"native-plans.json").exists() or not (root/"ordinary-lock.json").exists():time.sleep(12)
    freeze()
    qs=planning.inventory()
    choices={(r["id"],r["tier"]):r for r in study.read(root/"native-plans.json")}
    assert len(choices)==64
    opening=root/"native-openings";opening.mkdir(exist_ok=True)
    with (root/"worker.lock").open("a") as lock,study.context(root,root.name),source_only(root):
        fcntl.flock(lock,fcntl.LOCK_EX)
        assert study.native.live.USAGE_CEILING==90
        study.native.preflight()
        ids=[]
        for uid,tier,cap,arm in jobs(qs):
            q=qs[uid];choice=choices[uid,tier]; path=opening/(uid+"-"+tier+".json.gz")
            if not path.exists():search.store(path,packet.action_views(q,tier,choice))
            views=search.load(path);view=views[str(cap)][arm]
            body=prompt(q,view["source"],choice if arm!="ordinary" else None)
            digest=prepare.old.history.select.digest(body)
            case=f"answer/{tier}/{digest[:32]}"
            rec=study.native.session(case,body,ANSWER,study.native.MODELS[tier],True)
            o=root/"responses"/tier/uid/(arm+"-"+str(cap)+".json")
            data=dict(id=uid,tier=tier,cap=cap,arm=arm,receipt=case,promptSHA256=digest,
                      decision=rec["decision"],usage=rec["usage"],elapsedMs=sum(v["elapsedMs"] for v in rec["attempts"]),
                      tries=len(rec["attempts"]),sourceDigest=view["source"]["sha256"],sourceTokens=view["source"]["tokens"]+view["planSourceTokens"],
                      planReceipt=choice["receipt"] if arm!="ordinary" else None,
                      measuredPromptTokens=tokens(body),toolCalls=view["tableCalls"])
            assert data["sourceTokens"]<=cap
            study.write_once(o,data);ids.append(str(o.relative_to(root)))
            print("Verified native answer",len(ids),"/ 384",flush=True)
        study.write_once(root/"answers.json",dict(cases={p:study.filehash(root/p) for p in ids},
                         physicalSessions=len({study.read(root/p)["receipt"] for p in ids}),
                         planning=study.filehash(root/"native-plans.json"),seal=study.filehash(root/"answer-lock.json")))


if __name__=="__main__":run()
