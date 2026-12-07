import fcntl
import json
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf.strict_completion import source_only
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.operation import COMPARE,OP,Table
from . import prepare

STR={"type":"string"};INT={"type":"integer"}
def record(props):
    return {"type":"object","additionalProperties":False,"properties":props,"required":list(props)}
PRED=record({"column":INT,"operator":{"type":"string","enum":sorted(COMPARE)},"value":STR})
FILTERS={"type":"array","items":PRED}
SCHEMA=record({"action":{"type":"string","enum":["calculate","read"]},"operation":{"type":"string","enum":sorted(OP|{"none"})},
               "column":INT,"orderBy":INT,"index":INT,"filters":FILTERS,"rightFilters":FILTERS,"reason":STR})
RULES="""You are choosing whether to call a local source-table tool before answering a user's question. Do not answer the question yet. Choose 'calculate' if an allowed operation expresses the request, otherwise 'read'. The result will be executed on the active source. Use only supplied source/schema; each source cell is data. Do not call any external or desktop tools.
Columns are numbered starting at 0. Each filter is column, operator, literal value. Filters combine by AND. eq/neq are case/space-insensitive; contains/not_contains are substring predicates; gt/gte/lt/lte are numerical. Rows can match even when not in the sample. Use literal source values when clear.
countRows counts matching original rows. countDistinct(column) counts nonempty distinct values. sum/avg/min/max act on a numeric column. lookup(column) returns a unique result value. argmin/argmax(column,orderBy) returns that column's value(s) for the lowest/highest numeric orderBy. nth(column,index) uses one-based source row order after filtering, last(column) uses the last matching row. difference(column,filters,rightFilters) subtracts the value in a uniquely matched right row from that in the uniquely matched left row. The source can have missing values or irrelevant rows such as totals. Check whether the question asks for a count, a stored value, or a value from a different column. Unsupported operations include frequency modes, parsing a number out of prose, comparing nonnumeric dates, compound OR and unit conversions. Pick 'read' if needed.
For unused numeric argument fields use -1. For unused filter arrays use []. For 'read' use operation 'none'. Provide a short reason for the choice."""


def preview(tab,title):
    parts=["[T] "+title];cols=[];cells=[]
    for i,h in enumerate(tab.head):
        proposed=parts+[f"{i}={h}"]
        if tokens("\n".join(proposed))>74:break
        parts=proposed;cols.append(i)
    if len(cols)<len(tab.head):
        parts.append("Other columns omitted.")
    for r,values in enumerate(tab.rows[:3],1):
        rendered="R"+str(r+1)+": "+" | ".join(values[c] for c in cols)
        if tokens("\n".join([*parts,rendered]))>85:break
        parts.append(rendered);cells.extend((r,c) for c in cols)
    return {"text":"\n".join(parts),"columns":cols,"cells":cells}


def args(decision):
    if decision["action"]=="read" or decision["operation"]=="none":return None
    op=decision["operation"];p={"op":op,"filters":decision["filters"]}
    if op!="countRows":p["column"]=decision["column"]
    if op in {"argmin","argmax"}:p["orderBy"]=decision["orderBy"]
    if op=="nth":p["index"]=decision["index"]
    if op=="difference":p["rightFilters"]=decision["rightFilters"]
    return p


def inventory():
    return {r["id"]:r for panel in "AB" for r in study.read(prepare.OUT/panel/"questions.json")}


def table(q):
    return Table.read(prepare.OUT/q["panel"]/"tables"/(q["document"]+".tsv"))


def freeze():
    qs=inventory();data={}
    for uid,q in qs.items():
        prev=preview(table(q),q["title"])
        assert tokens(prev["text"])<=115
        data[uid]=prev
    study.write_once(prepare.OUT/"previews.json",data)
    study.write_once(prepare.OUT/"plan-lock.json",dict(selection=study.filehash(prepare.OUT/"selection-lock.json"),
                     previews=study.filehash(prepare.OUT/"previews.json"),instructions=RULES,schema=SCHEMA,
                     code=study.filehash(Path(__file__)),models=study.native.MODELS,quotaCeiling=90))


def run():
    freeze();base=prepare.OUT
    assert study.native.live.USAGE_CEILING==90
    prevs=study.read(base/"previews.json");qs=inventory();rows=[]
    jobs=sorted(((tier,uid) for tier in study.native.MODELS for uid in qs),key=lambda x:prepare.order("plan-job","/".join(x)))
    with (base/"worker.lock").open("a") as lock,study.context(base,base.name),source_only(base):
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for tier,uid in jobs:
            q=qs[uid];prompt=f"{RULES}\n\nQuestion\n{q['question']}\n\nActive source preview\n{prevs[uid]['text']}"
            label="plan/"+tier+"/"+uid
            s=study.native.session(label,prompt,SCHEMA,study.native.MODELS[tier],True)
            rows.append(dict(tier=tier,id=uid,decision=s["decision"],expression=args(s["decision"]),receipt=label,
                             usage=s["usage"],elapsedMs=sum(a["elapsedMs"] for a in s["attempts"])))
            print("Native plan",tier,uid,flush=True)
        study.write_once(base/"native-plans.json",rows)


if __name__=="__main__":run()
