"""Compare a maximum with the original named row and reopen the selection in a fresh MCP process."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.html_mixed_replay import MixedClient
from demo.library_transfer.mixed_operations.reader import CACHE, OUT, sources
from demo.library_transfer.sql_scalar_semantics.adapter import NativeTable
from demo.library_transfer.sql_table_transfer import prepare

QUERY = "Which district covers the greatest area, and how many square kilometers does it cover?"


def client():
    rpc = MixedClient(OUT, CACHE, full_tools=False)
    rpc.command = [*rpc.command[:2], "demo.library_transfer.row_selection.service", "--panel", "B"]
    return rpc


def run(save=None):
    with client() as rpc:
        opening = rpc.call("search_library", query=QUERY)
        rank, hit = next(
            (rank, hit)
            for rank, hit in enumerate(opening["hits"], 1)
            if "rowSelection" in hit and "Area_km" in hit["columns"]
        )
        columns = hit["columns"]
        name, area = columns.index("Name"), columns.index("Area_km")
        args = {"source": hit["source"], "revision": hit["revision"]}
        scalar = rpc.call("calculate", **args, expression={"op": "max", "column": area})
        plan = {"select": [name, area], "order": [{"column": area, "descending": True}], "limit": 1}
        selection = rpc.call("select_rows", **args, plan=plan)
        assert "citation" in selection and scalar["supported"]
        receipt = selection["citation"]
        support = rpc.call("open_selection", receipt=receipt, limit=8)
        excerpt = rpc.call("read_hit", **args, query=QUERY, hit=rank, action="nearby")
        assert excerpt["sources"]
    with client() as fresh:
        assert fresh.call("open_selection", receipt=receipt, limit=8) == support
    originals = sources("B")
    doc = next(d for d in originals if d["id"] == hit["source"])
    table = doc["table"]
    origin = table["origin"]
    path = prepare.CACHE / "spider-sql-transfer" / origin["member"]
    with closing(NativeTable.open(path, origin["table"], doc["revision"])) as db:
        (expected,) = db.db.execute('SELECT "Name", "Area_km" FROM "district" ORDER BY "Area_km" DESC LIMIT 1')
    assert selection["values"] == [list(expected)]
    result = dict(
        kind="Scripted MCP use on an unscoped search with an independent read of the original SQLite file.",
        sources=len(originals),
        question=QUERY,
        rankAmongThree=rank,
        source=doc["title"],
        offered=hit["actions"],
        scalarEvidence=scalar["evidence"],
        rowSelection=selection,
        originalProof=support,
        identicalAfterRestart=True,
    )
    if save is not None:
        study.write_once(save, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    run(parser.parse_args().save)
