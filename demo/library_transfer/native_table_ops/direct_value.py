"""Retrospective terminal-tool policy for short published table values, using actual native choices and costs."""
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.score import equivalent
from . import prepare, report, routing, routing_report


def run():
    root = prepare.OUT
    refs = {q["id"]:q["answer"] for p in "AB" for q in study.read(root/p/"eval/answers.json")}
    pre = {(v["id"],v["cap"]):v for v in study.read(routing.OUT/"routes.json")}
    archive = report.archived(root)
    conditions = defaultdict(dict)
    for r in report.load():
        conditions[r["id"],r["tier"],r["cap"]][r["arm"]] = r
    assert len(conditions)==128
    rows = defaultdict(list)
    wins = defaultdict(lambda:defaultdict(list))
    for (uid,tier,cap), arms in conditions.items():
        base = arms["full"]
        view = search.load(root/"native-openings"/f"{uid}-{tier}.json.gz")[str(cap)]["full"]
        result = view.get("result") or {}
        terminal = bool(result.get("certificate") and result["receiptSHA256"][:16] in view["toolText"])
        direct = dict(base)
        if terminal:
            cost = report.usage(root,base["physicalPlan"],archive)
            direct.update(exact=equivalent(result["answer"],refs[uid]),sourceTokens=view["planSourceTokens"]+tokens(view["toolText"]),
                          seconds=(cost["elapsedMs"]+view["serviceMs"])/1000,modelSessions=1,
                          input_tokens=cost["input_tokens"],cached_input_tokens=cost["cached_input_tokens"],output_tokens=cost["output_tokens"])
            assert direct["sourceTokens"]<=cap
        rule = pre[uid,cap]
        configs={"ordinary":(arms["ordinary"],False),"full":(base,False),"direct":(direct,terminal)}
        if rule["holdout"]:
            routed = rule["choice"]=="full"
            configs.update(selective=(base if routed else arms["ordinary"],False),
                           selectiveDirect=(direct if routed else arms["ordinary"],terminal and routed))
        for size in ("all32","heldout28") if rule["holdout"] else ("all32",):
            for name,(row,sent) in configs.items():
                if size=="all32" and name.startswith("selective"):
                    continue
                for group in ("both",tier):
                    k=f"{size}/{cap}/{group}/{name}"
                    rows[k].append(dict(**row,terminal=sent))
                    wins[k][row["panel"],row["cohort"],uid].append(int(row["exact"])-int(arms["ordinary"]["exact"]))
    metrics={}
    for k, group in rows.items():
        metrics[k]=dict(n=len(group),exact=sum(r["exact"] for r in group),terminal=sum(r["terminal"] for r in group),
                        vsOrdinary=routing_report.paired(wins[k]),medianSeconds=round(median(r["seconds"] for r in group),2),
                        **{field:round(mean(r[field] for r in group),2) for field in (
                            "sourceTokens","modelSessions","input_tokens","cached_input_tokens","output_tokens")})
    out=root/"terminal-calculation"
    study.write_once(out/"results.json",dict(design="Retrospective after native denotation outcomes. On a complete in-budget calculation display the exact returned values, expression and actual source receipt without asking for generated final prose. On an absent, failed or over-budget action use the original measured two-turn response. Charge native plan once and the local execution; on fallback retain both native calls. Additional selective analysis uses the existing frozen question and size rule on the original 28-source policy reserve.",
                    sourceSeal=study.filehash(root/"answers.json"),groups=metrics))
    content=["# Can an application show the verified value without another model turn?",
             "This exploratory replay applies to an application that can display a short computed result and its citation as the final response. For a complete result with a resolvable handle within the source cap, it displays the exact expression and returned value. For an unsupported operation or a caller that elected to read, it uses the actual two-turn ordinary-fill answer already obtained. It retains complete calculations of the wrong quantity as errors. The model never rephrased a terminal result in this replay. Published-value agreement is the measured endpoint. The original blind final-answer-support endpoint applies to the separate interactive trial.",
             table(["Sources","Cap","Action policy","Exact","Terminal results","Mean source","Mean calls","Mean host input / cached / output","Median seconds","Change vs ordinary, pp"],[
                 [size,cap,method,f"{v['exact']}/{v['n']}",v["terminal"],v["sourceTokens"],v["modelSessions"],
                  f"{v['input_tokens']} / {v['cached_input_tokens']} / {v['output_tokens']}",v["medianSeconds"],v["vsOrdinary"]["changePP"]]
                 for size,methods in (("all32",("ordinary","full","direct")),("heldout28",("ordinary","selective","selectiveDirect")))
                 for cap in (160,900) for method in methods for v in [metrics[f"{size}/{cap}/both/{method}"]]]),
             "The source charge on a terminal case includes the original preview and the native-generated operation's bounded service result. Prompt, schema, actual plan arguments and model usage remain charged to the original native caller. Opening an entire citation ledger is available on demand. An assistant host that always requires another generated final message cannot realize that saved call through this mechanism. Daily deployment costs, ambiguous real-world intentions and explanatory answers remain open.",
             "[All original model-tier counts and paired source intervals](results.json) · [Primary native answer results](../reports/32-denotations.md) · [Original typed service](../../../../demo/library_transfer/native_table_ops/service.py)"]
    (out/"readout.md").write_text("\n\n".join(content)+"\n")


if __name__ == "__main__":
    run()
