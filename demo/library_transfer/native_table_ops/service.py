"""Read-only MCP calculation and reopening of the exact original input-cell receipt."""
import argparse
import json
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import operation
from fli_demo.section_mcp import Server,serve
from . import planning


def short(t,p,result,cap):
    if result["answer"] is None:return "[C] No calculation: "+result["reason"]+"."
    cert=result["receipt"];sha=result["receiptSHA256"]
    scope="Complete table" if result["certificate"] else "Partial visible rows"
    name=p["op"];col=t.head[p["column"]] if "column" in p else ""
    by=f" ordered by {t.head[p['orderBy']]}" if "orderBy" in p else ""
    def clauses(filters):
        return ", ".join(f"{t.head[a['column']]} {a['operator']} {a['value']}" for a in filters)
    f=clauses(p.get("filters",[]));right=clauses(p.get("rightFilters",[]))
    expression=f"{name}({col}{by})"+(f" where {f}" if f else "")+(f" minus where {right}" if right else "")
    if p["op"]=="nth":expression+=f" row {p['index']}"
    handle=sha[:16]; answer=", ".join(result["answer"])
    text=f"[C] {scope}. {expression} = {answer}. Receipt {handle}."
    if tokens(text)>cap:
        return "[C] The calculation description and result exceed the remaining source budget."
    examples=cert["inputCells"][:2]
    detail=text+" Inputs "+", ".join(f"{c}={v}" for c,v in examples)+"."
    return detail if examples and tokens(detail)<=min(cap,70) else text


class TableServer(Server):
    def __init__(self,t,cols,visible=None,response_cap=90):
        self.t=t;self.cols=set(cols);self.visible=visible;self.response_cap=response_cap
        self.initialized=False;self.ready=False;self.ledger={};self.last=None
        self.tools={"calculate_table":None,"open_calculation_receipt":None}

    def tool_list(self):
        return [
            {"name":"calculate_table","description":"Calculate on the active source table and receive an original-cell receipt.",
             "inputSchema":{"type":"object","properties":{"expression":{"type":"object"}},"required":["expression"],"additionalProperties":False},
             "annotations":{"readOnlyHint":True,"openWorldHint":False}},
            {"name":"open_calculation_receipt","description":"Resolve the original source revision, expression and a page of its input cells.",
             "inputSchema":{"type":"object","properties":{"receipt":{"type":"string"},"offset":{"type":"integer","minimum":0}},
                            "required":["receipt"],"additionalProperties":False},"annotations":{"readOnlyHint":True,"openWorldHint":False}},
        ]

    def call(self,name,args):
        if name=="open_calculation_receipt":
            handle=args.get("receipt");start=args.get("offset",0)
            if handle not in self.ledger or type(start) is not int or start<0:raise ValueError("Unknown source receipt or offset")
            receipt=self.ledger[handle];cells=receipt["inputCells"];position=receipt["inspectedRows"]
            return dict(source=receipt["tableSHA256"],expression=receipt["expression"],answer=receipt["answer"],
                        coverageComplete=receipt["coverageComplete"],cells=cells[start:start+25],
                        scannedRows=position[start:start+25],matchedRows=receipt["matchingRows"][start:start+25],
                        nextOffset=start+25 if start+25<max(len(cells),len(position)) else None)
        p=args.get("expression")
        if not operation.validate(self.t,p):
            self.last={"answer":None,"certificate":False,"reason":"invalid operation"}
        else:
            cols={p[k] for k in ("column","orderBy") if k in p}|{f["column"] for f in p.get("filters",[])+p.get("rightFilters",[])}
            if not cols<=self.cols:self.last={"answer":None,"certificate":False,"reason":"unavailable column"}
            else:self.last=operation.execute(self.t,p,self.visible)
        if "receipt" in self.last:self.ledger[self.last["receiptSHA256"][:16]]=self.last["receipt"]
        return {"text":short(self.t,p,self.last,self.response_cap)}

    def handle(self,msg):
        reply=super().handle(msg)
        if reply and msg.get("method")=="tools/call" and not reply.get("result",{}).get("isError"):
            obj=reply["result"].get("structuredContent")
            if isinstance(obj,dict) and "text" in obj:
                reply["result"]={"content":[{"type":"text","text":obj["text"]}]}
        return reply


def request(s,p):
    def rpc(n,method,params):
        return s.handle(dict(jsonrpc="2.0",id=n,method=method,params=params))
    assert rpc(1,"initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"native-table-replay","version":"1"}})
    s.handle(dict(jsonrpc="2.0",method="notifications/initialized"))
    data=rpc(2,"tools/call",{"name":"calculate_table","arguments":{"expression":p}})
    assert not data["result"].get("isError"),data
    return data["result"]["content"][0]["text"]


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("question_id",help="One of the original case handles in questions.json; only its source identity is used.")
    a=cli.parse_args();q=planning.inventory()[a.question_id];t=planning.table(q)
    serve(TableServer(t,list(range(len(t.head)))))
