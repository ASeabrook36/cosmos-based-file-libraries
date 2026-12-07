"""Replay one local date-reader MCP study and check every selected cell against the original XLSX."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from fli_demo.dated_worksheet_mcp import DatedWorksheetLibrary
from fli_demo.precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from fli_demo.section_mcp import PROTOCOL, encoded
from fli_demo.worksheet_grid_mcp import ENTRY, WorksheetLibrary

ROOT = Path(__file__).resolve().parents[3]
READER = ROOT / "src/fli_demo/precise_worksheet_dates_mcp.py"
READER_SEAL = "c559f8333ebbe4d07157ca36f8987308c281a63ae2701d647debcaf02c8b37a8"
FIELD = "valuesUnderRequestedDates"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def native_searches(corpus, questions):
    def request(i, method, params):
        return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}

    messages = [
        request(
            1,
            "initialize",
            {
                "protocolVersion": PROTOCOL,
                "clientInfo": {"name": "local-source-audit", "version": "1"},
                "capabilities": {},
            },
        ),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request(2, "tools/list", {}),
    ]
    messages.extend(
        request(q["id"], "tools/call", {"name": "search_passages", "arguments": {"query": q["question"]}})
        for q in questions
    )
    completed = subprocess.run(
        [sys.executable, "-m", "fli_demo.precise_worksheet_dates_mcp", "--corpus", str(corpus.resolve())],
        input="".join(encoded(m) + "\n" for m in messages),
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )
    responses = [json.loads(line) for line in completed.stdout.splitlines()]
    assert completed.stderr == "" and len(responses) == len(questions) + 2
    assert responses[0]["result"]["protocolVersion"] == PROTOCOL
    assert [t["name"] for t in responses[1]["result"]["tools"]] == ["search_passages"]
    packets = {}
    for q, response in zip(questions, responses[2:], strict=True):
        assert response["id"] == q["id"]
        out = response["result"]
        assert out["isError"] is False
        packet = out["structuredContent"]
        assert out["content"] == [{"type": "text", "text": encoded(packet)}]
        packets[q["id"]] = packet
    return packets


def native_headers(sheet, grid, col):
    anchors = []
    for row in range(grid["headerRows"][0], grid["headerRows"][1] + 1):
        address = f"{get_column_letter(col)}{row}"
        parents = [str(merge) for merge in sheet.merged_cells.ranges if address in merge]
        assert len(parents) <= 1
        coord = parents[0] if parents else address
        if coord not in anchors and sheet[coord.split(":")[0]].value is not None:
            anchors.append(coord)
    return anchors, [str(sheet[anchor.split(":")[0]].value) for anchor in anchors]


def audit(packet, library, books, originals):
    checked = []
    lines = {}
    for src in packet["sources"]:
        doc = src["document"]
        begin, end = src["start_line"], src["end_line"]
        assert "".join(originals[doc][begin - 1 : end]) == src["text"]
        assert src["citation"] == f"{doc}:L{begin}-L{end}"
        lines.setdefault(doc, set()).update(range(begin, end + 1))
    for src in packet["sources"]:
        doc = src["document"]
        grid = library.grids[doc]
        sheet = books[doc][grid["worksheet"]]
        for hint in src.get(FIELD, []):
            cell = sheet[hint["cell"]]
            assert str(cell.value) == hint["value"]
            assert src["start_line"] <= cell.row <= src["end_line"]
            assert str(sheet[f"{grid['keyColumn']}{cell.row}"].value) == hint["rowLabel"]
            anchors, labels = native_headers(sheet, grid, cell.column)
            assert anchors == hint["headerCells"] and labels == hint["printedHeaders"]
            native_context = {sheet[addr.split(":")[0]].row for addr in anchors} | set(
                grid["titleRows"] + grid["dateRows"]
            )
            assert native_context <= lines[doc]
            checked.append({"document": doc, **hint, "dataRowCitation": src["citation"]})
    assert len({(v["document"], v["cell"]) for v in checked}) == len(checked)
    return checked


def replay(library_root):
    corpus = library_root / "corpus"
    qfile = library_root / "evaluation/questions.json"
    gold = library_root / "provenance/independent-gold-check.json"
    questions = json.loads(qfile.read_bytes())
    evidence = json.loads(gold.read_bytes())
    assert digest(READER.read_bytes()) == READER_SEAL
    packets = native_searches(corpus, questions)
    precise = PreciseWorksheetLibrary(corpus)
    year_only = DatedWorksheetLibrary(corpus)
    baseline = WorksheetLibrary(corpus, "grid_paths")
    books = {}
    source_lines = {}
    counts, rows, inputs = Counter(), [], {}
    try:
        for doc, grid in precise.grids.items():
            original = library_root / "originals" / grid["workbook"]
            assert digest(original.read_bytes()) == grid["workbookSHA256"] == evidence["nativeSHA256"][original.name]
            assert digest((corpus / doc).read_bytes()) == grid["sourceSHA256"]
            books[doc] = load_workbook(original, read_only=False, data_only=False)
            source_lines[doc] = (corpus / doc).read_text().splitlines(keepends=True)
            context = []
            sheet = books[doc][grid["worksheet"]]
            merged = {str(rectangle) for rectangle in sheet.merged_cells.ranges}
            for n in grid["titleRows"] + grid["dateRows"]:
                entries = ENTRY.findall(source_lines[doc][n - 1])
                assert entries
                for ref, quoted in entries:
                    if ":" in ref:
                        assert ref in merged
                    anchor = sheet[ref.split(":")[0]]
                    assert anchor.row == n and str(anchor.value) == json.loads(quoted)
                    context.append({"nativeRange": ref, "value": str(anchor.value)})
            inputs[doc] = {
                "workbookSHA256": grid["workbookSHA256"],
                "snapshotSHA256": grid["sourceSHA256"],
                "verifiedTitlesAndReleaseLines": context,
            }
        for q in questions:
            case, query = q["id"], q["question"]
            base = baseline.search(query)
            old = year_only.search(query)
            packet = packets[case]
            assert packet == precise.search(query)
            original_only = {
                **packet,
                "sources": [{k: v for k, v in s.items() if k != FIELD} for s in packet["sources"]],
            }
            assert encoded(base).encode() == encoded(original_only).encode()
            hints = audit(packet, precise, books, source_lines)
            old_cells = {(s["document"], r["cell"]) for s in old["sources"] for r in s.get("valuesUnderNamedYears", [])}
            new_cells = {(r["document"], r["cell"]) for r in hints}
            observations = [o for o in evidence["observations"] if o["id"].startswith(case + "C") and o.get("cell")]
            targets = {(o["source"] + ".md", o["cell"]) for o in observations}
            data_targets = {(o["source"] + ".md", o["cell"]) for o in observations if o.get("rowHeader")}
            counts.update(
                questions=1,
                originalPacketsIdentical=1,
                nativeMCPCalls=1,
                previousHintCells=len(old_cells),
                exactDateHintCells=len(hints),
                verifiedNativeHeaderAnchors=sum(len(h["headerCells"]) for h in hints),
                listedNativeTargets=len(targets),
                listedDataTargets=len(data_targets),
                previousTargetsInHints=len(targets & old_cells),
                preciseTargetsInHints=len(targets & new_cells),
                previousDataTargetsInHints=len(data_targets & old_cells),
                preciseDataTargetsInHints=len(data_targets & new_cells),
            )
            rows.append(
                {
                    "id": case,
                    "question": query,
                    "previousHintCells": sorted(old_cells),
                    "verifiedHints": hints,
                    "independentTargets": sorted(targets),
                    "preciseTargetsInHints": sorted(targets & new_cells),
                    "previousTargetsInHints": sorted(targets & old_cells),
                    "originalPacketSHA256": digest(encoded(base).encode()),
                    "returnedPacketSHA256": digest(encoded(packet).encode()),
                    "addedUTF8Bytes": len(encoded(packet).encode()) - len(encoded(base).encode()),
                }
            )
    finally:
        for book in books.values():
            book.close()
    return {
        "scope": "Retrieval-only replay of 12 consumed questions. No new model calls.",
        "sealedReaderSHA256": READER_SEAL,
        "priorYearReaderSHA256": digest((READER.parent / "dated_worksheet_mcp.py").read_bytes()),
        "testSHA256": digest((ROOT / "tests/test_precise_worksheet_dates.py").read_bytes()),
        "verifierSHA256": digest(Path(__file__).read_bytes()),
        "questionSHA256": digest(qfile.read_bytes()),
        "independentOriginalObservationsSHA256": digest(gold.read_bytes()),
        "originalSources": inputs,
        "transport": "Local stdio MCP search_passages, verified both returned representations.",
        "counts": dict(counts),
        "cases": rows,
        "modelCalls": 0,
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=ROOT / "demo/source_context/public_census/earlier_editions")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = replay(args.library)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result["counts"], indent=2))
