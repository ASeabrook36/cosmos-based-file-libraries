import json
import subprocess
import sys

from demo.library_transfer.native_table_ops import answers,packet,planning,prepare,service
from demo.library_transfer.verified_table_ops import operation


def test_verified_frontend_and_paged_source_receipt(tmp_path):
    f=tmp_path/"table.tsv";f.write_text("Town\tJobs\nNorth\t4\nSouth\t5\n")
    t=operation.Table.read(f);expr=dict(op="sum",column=1,filters=[])
    s=service.TableServer(t,[0,1]);txt=service.request(s,expr)
    assert "Complete table" in txt and "= 9" in txt
    rec=s.last;handle=rec["receiptSHA256"][:16]
    assert s.call("open_calculation_receipt",{"receipt":handle})["cells"]==[["R2C2","4"],["R3C2","5"]]
    other=service.TableServer(t,[0,1],{(1,1)})
    txt=service.request(other,expr)
    assert "Partial visible rows" in txt and "= 4" in txt and "9" not in txt.split(". Receipt")[0]
    fail=service.TableServer(t,[0]);assert "unavailable column" in service.request(fail,expr)


def test_real_stdio_roundtrip_matches_local_model_dispatch():
    q=next(iter(planning.inventory().values())); uid=q["id"];t=planning.table(q)
    e={"op":"countRows","filters":[]}
    msgs=[{"id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"verify","version":"1"}}},
          {"method":"notifications/initialized"},
          {"id":2,"method":"tools/call","params":{"name":"calculate_table","arguments":{"expression":e}}}]
    native=subprocess.run([sys.executable,"-m","demo.library_transfer.native_table_ops.service",uid],
                          input="".join(json.dumps({"jsonrpc":"2.0",**m})+"\n" for m in msgs),
                          capture_output=True,text=True,check=True)
    reply=json.loads(native.stdout.splitlines()[-1]);expected=service.request(service.TableServer(t,range(len(t.head))),e)
    assert reply["result"]["content"][0]["text"]==expected


def test_cumulative_evidence_caps_and_partial_inputs():
    q=next(iter(planning.inventory().values())); choice={"expression":{"op":"countRows","filters":[]}}
    views=packet.action_views(q,"sol",choice)
    for cap in (160,900):
        row=views[str(cap)]
        assert all(v["planSourceTokens"]+v["source"]["tokens"]<=cap for v in row.values())
        assert row["ordinary"]["tableCalls"]==0 and row["full"]["tableCalls"]==1
        exposed={r for r,c in row["ordinary"]["source"]["visibleCells"]}
        receipt=row["visible"]["result"]["receipt"]
        assert set(receipt["inspectedRows"])=={r+1 for r in exposed}


def test_demo_advertises_and_executes_native_expression():
    import jsonschema
    import pytest
    from demo.library_transfer.native_table_ops.demo_server import DemoServer

    q = planning.inventory()["48687f53b0289402"]
    server = DemoServer(planning.table(q), q["title"])
    expr = {"op": "argmax", "column": 1, "orderBy": 3, "filters": []}
    schema = next(s["inputSchema"] for s in server.tool_list() if s["name"] == "calculate_table")
    jsonschema.validate({"expression": expr}, schema)
    assert server.call("describe_table", {})["columns"][3] == {"index": 3, "header": "Silver"}
    assert "Sweden" in service.request(server, expr)
    with pytest.raises(ValueError, match="Unexpected arguments"):
        server.call("calculate_table", {"expression": {"op": "countRows", "orderBy": 3}})
