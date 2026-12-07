"""Check exact row, original header and edition visibility on generated source-only development fixtures."""

import argparse
import hashlib
import io
import json
import re
import statistics
import tempfile
import time
import zipfile
from pathlib import Path

from openpyxl import Workbook, load_workbook

from fli_demo.file_library_mcp import covered
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.native_source import import_library, load_map
from fli_demo.section_mcp import encoded
from fli_demo.worksheet_grid import project

REPO = Path(__file__).resolve().parents[3]
YEARS = (2023, 2024, 2025, 2026, 2027, 2028)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(book, path):
    raw = io.BytesIO()
    book.save(raw)
    # Office/ZIP package timestamps are incidental to these generated source values.
    with zipfile.ZipFile(raw) as src, zipfile.ZipFile(path, "w") as dest:
        for name in sorted(src.namelist()):
            data = src.read(name)
            if name == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(?:created|modified)\b[^>]*>)[^<]+", rb"\g<1>2020-01-01T00:00:00Z", data)
            zi = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            dest.writestr(zi, data)


def generate(root):
    originals = root / "flat-originals"
    originals.mkdir()
    library = root / "source-library"
    for year in YEARS:
        wb = Workbook()
        ws = wb.active
        ws.title = "Dispatch"
        ws.append([f"Dispatch charges for FY{year}"])
        ws.merge_cells("A1:D1")
        ws.append([f"Effective date: January 1, {year}"])
        ws.append(["ZIP", "FiscalYear", "October", "DestinationID"])
        ws.append(["00137", year, year - 1800, "A-09"])
        ws.append(["00349", year, year - 1801, "Second"])
        for i in range(17):
            ws.append([str(45000 + i), year, 37 + i, "Wide"])
        save(wb, originals / f"dispatch-{year}.xlsx")
    import_library(originals, library)
    for y in (2025, 2026):
        wb = Workbook()
        ws = wb.active
        ws.title = "Volume"
        ws.append(["row headers in column A and column headers in rows 3 through 4"])
        ws.append(["Orchard inventory"])
        ws.append(["Branch", "Storage", None, "Transit"])
        ws.append([None, "Crates", "Litres", "Crates", "Litres"])
        for loc in ("York", "New York", "Riverside"):
            ws.append([loc, y - 2020, 18, 4, 13])
        ws.append([f"Release Date: January {y}"])
        for span in ("A1:E1", "A2:E2", "A3:A4", "B3:C3", "D3:E3", "A8:E8"):
            ws.merge_cells(span)
        path = root / f"orchard-{y}.xlsx"
        save(wb, path)
        value, grid = project(path)
        name = path.name + ".md"
        (library / "corpus" / name).write_text(value)
        (library / "provenance" / (name + ".grid.json")).write_text(json.dumps(grid))
    (library / "corpus" / "procedures.md").write_text(
        "# Approval procedure\n\nThe local chair grants exceptions in New York.\n"
    )
    return library


def flat_targets(root, library, years, physical=4):
    gold = {}
    for y in years:
        name = f"dispatch-{y}.xlsx"
        m = load_map(library, name + ".md")
        raw = root / "flat-originals" / name
        wb = load_workbook(raw, read_only=True)
        try:
            ws = wb["Dispatch"]
            assert ws.cell(physical, 1).value == "00137"
            assert ws.cell(physical, 3).value == y - 1800
            assert "Effective date" in ws["A2"].value and ws["A3"].value == "ZIP"
        finally:
            wb.close()
        assert m["sourceSHA256"] == sha(raw.read_bytes())
        targets = {
            n
            for lo, hi, xl, *_, role, _profile in m["ranges"]
            for n in range(lo, hi + 1)
            if role in {"title", "context", "header"} or role == "data" and xl + n - lo == physical
        }
        assert len(targets) == 4
        gold[name + ".md"] = targets
    return gold


def worksheet_targets(root, years, physical=6):
    gold = {}
    for y in years:
        file = root / f"orchard-{y}.xlsx"
        wb = load_workbook(file, read_only=True)
        try:
            ws = wb["Volume"]
            assert ws.cell(physical, 1).value == "New York"
            assert ws.cell(2, 1).value == "Orchard inventory" and "Release Date" in ws.cell(8, 1).value
            assert ws.cell(3, 2).value == "Storage" and ws.cell(4, 2).value == "Crates"
        finally:
            wb.close()
        gold[file.name + ".md"] = {2, 3, 4, physical, 8}
    return gold


def run(root):
    lib = generate(root)
    corpus = lib / "corpus"
    six = flat_targets(root, lib, YEARS)
    one = flat_targets(root, lib, [2025])
    pair = flat_targets(root, lib, [2023, 2028])
    grids = worksheet_targets(root, [2025, 2026])
    grid = worksheet_targets(root, [2025])
    cases = [
        ("all ZIP editions", "What is the October amount for ZIP 00137?", six, 6),
        ("explicit fiscal year", "For ZIP code 00137 fiscal year 2025, give October.", one, 1),
        ("two nonadjacent editions", "Compare ZIP 00137 between FY2023 and FY2028.", pair, 2),
        ("printed ID", "What was October for Destination ID A-09?", six, 6),
        ("same worksheet row across editions", "Which storage crates are printed for New York?", grids, 2),
        ("explicit workbook scope", "Which litres for New York in orchard-2025.xlsx?", grid, 1),
        ("large matching scope", "Read DestinationID Wide", {}, 102),
        ("currency", "What was the charge of $00137?", {}, 0),
        ("named field with currency", "Can we pay the $ 00137 ZIP charge?", {}, 0),
        ("policy and matching place", "Who grants exceptions in New York?", {}, 0),
        ("policy shares workbook subject", "What orchard policy exception applies in New York?", {}, 0),
        ("two keys", "Compare ZIP 00137 and 00349.", {}, 0),
        ("absent key", "Does ZIP 00348 have an entry with fee 00137?", {}, 0),
        ("absent fiscal year", "What is ZIP 00137 in FY2099?", {}, 0),
        ("absent workbook", "What are the crates for New York in nonexistent.xlsx?", {}, 0),
    ]
    servers = {mode: IndexedServer(corpus, mode) for mode in ("passages", "library", "indexed")}
    out = []
    durations = {k: [] for k in servers}
    for label, q, gold, count in cases:
        packets = {}
        for mode, s in servers.items():
            start = time.perf_counter_ns()
            packets[mode] = s.call("search_passages", {"query": q})
            durations[mode].append((time.perf_counter_ns() - start) / 1e6)
            for r in packets[mode]["sources"]:
                raw = (corpus / r["document"]).read_bytes()
                text = "".join(raw.decode().splitlines(keepends=True)[r["start_line"] - 1 : r["end_line"]])
                assert r["text"] == text and r["source_sha256"] == sha(raw)
        literal, base, aug = packets.values()
        assert base["sources"][: len(literal["sources"])] == literal["sources"]
        n = len(base["sources"])
        assert aug["sources"][:n] == base["sources"] and not (covered(aug["sources"][n:]) & covered(base["sources"]))
        m = aug.get("indexedRows", {})
        assert m.get("matchedRows", 0) == count
        if count == 0:
            assert aug == base
        elif gold:
            assert m["includedRows"] == count
        else:
            assert (
                m["includedRows"] == 0 and m["readMore"]["name"] == "lookup_rows" and aug["sources"] == base["sources"]
            )
        coord = {(d, n) for d, lines in gold.items() for n in lines}
        coverage = {mode: len(coord & covered(p["sources"])) for mode, p in packets.items()}
        assert not coord or coverage["indexed"] == len(coord)
        out.append(
            {
                "case": label,
                "question": q,
                "matchedRows": count,
                "includedRows": m.get("includedRows", 0),
                "independentlyRequiredOriginalLines": len(coord),
                "requiredLinesDeliveredByMode": coverage,
                "indexedAdditionalSerializedBytes": len(encoded(aug).encode()) - len(encoded(base).encode()),
                "indexedAddedSourceRanges": len(aug["sources"]) - n,
            }
        )
    answerable = [x for x in out if x["independentlyRequiredOriginalLines"]]
    module = REPO / "src/fli_demo/indexed_library_mcp.py"
    return {
        "schema": "fli.local-indexed-library-development.v1",
        "productSHA256": sha(module.read_bytes()),
        "testSHA256": sha((REPO / "tests/test_indexed_library_mcp.py").read_bytes()),
        "generatorSHA256": sha(Path(__file__).read_bytes()),
        "fixtureCorpusSHA256": {f.name: sha(f.read_bytes()) for f in sorted(corpus.glob("*.md"))},
        "summary": {
            "answerableCases": len(answerable),
            "casesWithAllRequiredOriginalLines": {
                mode: sum(
                    x["requiredLinesDeliveredByMode"][mode] == x["independentlyRequiredOriginalLines"]
                    for x in answerable
                )
                for mode in servers
            },
            "identicalNegativeControls": sum(x["matchedRows"] == 0 for x in out),
            "fallbackCases": sum(x["matchedRows"] > 0 and x["includedRows"] == 0 for x in out),
            "medianSearchMsOnThisDevelopmentMatrix": {k: round(statistics.median(v), 3) for k, v in durations.items()},
        },
        "modelCalls": 0,
        "azureRequests": 0,
        "cases": out,
        "scope": "Generated development fixtures test source delivery and conservative activation. Required lines "
        "include the native title, declared date, all headers and the requested data row. The native source "
        "files were independently reopened to verify the target row, headers and dates. No answer-model "
        "accuracy, held-out performance or remote latency is inferred.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--fixture-root", type=Path, help="Optional new directory for an inspectable demo library")
    a = p.parse_args()
    if a.fixture_root:
        a.fixture_root.mkdir(parents=True, exist_ok=False)
        report = run(a.fixture_root)
    else:
        with tempfile.TemporaryDirectory() as d:
            report = run(Path(d))
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    print(report["summary"])
