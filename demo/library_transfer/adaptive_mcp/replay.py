"""Exercise passage, calculation and edition offers from one mixed-library search, over stdio."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.html_mixed_replay import MixedClient
from demo.library_transfer.table_mcp.replay import CACHE, resolved
from demo.library_transfer.version_mcp.example_files import EXAMPLE


def client(root):
    rpc = MixedClient(root, CACHE, full_tools=False)
    rpc.command[2] = "demo.library_transfer.adaptive_mcp.service"
    rpc.command.extend(
        [
            "--manifest",
            str(EXAMPLE / "connector.json"),
            "--manifest-sha256",
            (EXAMPLE / "connector.sha256").read_text().strip(),
        ]
    )
    return rpc


def run(save=None):
    office = study.ROOT / "demo/table_citation_lab/native/originals"
    manifest = study.read(EXAMPLE / "connector.json")
    groups = {s["id"]: s for s in manifest["series"]}
    with tempfile.TemporaryDirectory(prefix="library-one-library-") as temp:
        root = Path(temp) / "library"
        shutil.copytree(EXAMPLE / "originals", root)
        for name in ("datasets.xlsx", "breakdown.docx"):
            shutil.copy2(office / name, root / name)
        with client(root) as rpc:
            names = [t["name"] for t in rpc.request("tools/list")["tools"]]
            assert {"search_library", "calculate_table", "list_versions", "open_version"}.issubset(names)
            query = rpc.call("search_library", query="Finance Act 2003 Schedule 10 Part 1", max_tokens=900)
            supported = [h for h in query["hits"] if "editionHistory" in h]
            assert supported
            # Follow the action actually attached to the first relevant series hit. The other Part 1 is a competitor.
            expected_group = next(g for g in groups.values() if "Schedule 10" in g["title"])
            hit = next(h for h in supported if h["editionHistory"]["arguments"]["series_id"] == expected_group["id"])
            offer = hit["editionHistory"]
            inventory = rpc.call(offer["tool"], **offer["arguments"])
            assert inventory["indexedRevisions"] == len(expected_group["revisions"]) == 4
            editions = [rpc.call("open_version", address=r["address"]) for r in inventory["revisions"]]
            assert {r["revision"]["document"] for r in editions} == {r["document"] for r in expected_group["revisions"]}
            for row in editions:
                original = (root / row["revision"]["document"]).read_bytes().decode("utf-8")
                assert row["text"] == original[row["startChar"] : row["endChar"]]
            edition = editions[0]
            selection_rank = query["hits"].index(hit) + 1

            query = rpc.call("search_library", query="Fiji earthquakes quakes depth stations Richter", max_tokens=900)
            table = resolved(rpc.call, query, "datasets.xlsx", "quakes")
            col = table["columns"].index("depth")
            value = rpc.call(
                "calculate_table",
                table=table["table"],
                revision=table["revision"],
                expression=dict(op="countRows", filters=[dict(column=col, operator="gte", value="600")]),
            )
            first = rpc.call("open_calculation", receipt=value["receipt"], limit=3)
            wb = load_workbook(root / "datasets.xlsx", read_only=True)
            try:
                sheet = iter(wb["quakes"].values)
                assert next(sheet)[col] == "depth"
                expected = sum(int(row[col]) >= 600 for row in sheet)
            finally:
                wb.close()
            assert int(value["value"][0]) == expected == 96
            assert value["rows"]["checked"] == value["rows"]["total"] == 1000

            query = rpc.call(
                "search_library",
                query="M&IE Breakfast Lunch Dinner incidental First Last Day of Travel",
                max_tokens=900,
            )
            meal = resolved(rpc.call, query, "breakdown.docx")
            plan = dict(
                op="sum", column=meal["columns"].index("Lunch"), filters=[dict(column=0, operator="gte", value="$80")]
            )
            total = rpc.call("calculate_table", table=meal["table"], revision=meal["revision"], expression=plan)
            proof = rpc.call("open_calculation", receipt=total["receipt"], limit=32)
            operands = [e["value"] for e in proof["events"] if e["kind"] == "operand" and e["column"] == plan["column"]]
            assert len(operands) == 3 and int(total["value"][0]) == sum(int(s.lstrip("$")) for s in operands) == 71

            query = rpc.call(
                "search_library", query="colleague standalone file ordinary passage search", max_tokens=900
            )
            plain = next(h for h in query["hits"] if h["original"]["file"] == "reading-note.txt")
            assert "editionHistory" not in plain and "tableCalculations" not in plain
            nearby = next(o for o in plain["offers"] if o["kind"] == "nearby")
            opened = rpc.call(
                "open_evidence",
                document=plain["document"],
                revision=query["revisions"][plain["document"]],
                anchor_line=nearby["anchorLine"],
                handle=nearby["handle"],
                max_tokens=160,
            )
            assert "standalone file" in opened["evidence"]
            original_line = (root / plain["original"]["file"]).read_text().splitlines()[-1]
            assert original_line in opened["evidence"]
            usage = len(rpc.receipts)
        with client(root) as fresh:
            assert fresh.call("open_version", address=edition["revision"]["address"]) == edition
            assert fresh.call("open_calculation", receipt=value["receipt"], limit=3) == first
        out = dict(
            originalFiles=sum(p.is_file() for p in root.rglob("*")),
            tools=names,
            editions=dict(
                searchHit=hit["original"],
                rank=selection_rank,
                action=offer,
                title=inventory["title"],
                enumerated=[r["versionLabel"] for r in inventory["revisions"]],
                firstAddress=edition["revision"]["address"],
                verifiedReopen=True,
            ),
            table=dict(
                original="datasets.xlsx",
                sheet=table["source"],
                column=table["columns"][col],
                checked=value["rows"]["checked"],
                matched=expected,
                verifiedReopen=True,
            ),
            wordTable=dict(original="breakdown.docx", matched=3, dollars=71, checked=total["rows"]["checked"]),
            prose=dict(original=plain["original"], offered=nearby["kind"], verifiedOpen=True),
            transportMessagesFirstSession=usage,
            kind="scripted real stdio calls",
        )
        if save:
            study.write_once(save, out)
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--save", type=Path)
    run(cli.parse_args().save)
