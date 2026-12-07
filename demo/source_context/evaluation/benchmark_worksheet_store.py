"""Compare two persistent item layouts against every row in six original Census workbooks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from fli_demo.context_projection_records import packed, sha
from fli_demo.native_source_audit import underlying
from fli_demo.worksheet_store import MODES, WorksheetStore, item_id, key_text

ROOT = Path(__file__).resolve().parents[3]
FOLDERS = (ROOT / "demo/source_context/libraries/census", ROOT / "demo/source_context/public_census/earlier_editions")
LABELS = (
    "South Dakota",
    "North Dakota",
    "New York",
    "District of Columbia",
    "Puerto Rico",
    "United States",
    "Montana",
    "Nonesuch",
)
SEED = 27122026


def stats(values):
    return {
        "n": len(values),
        "median": round(median(values), 5),
        "p95": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 5),
    }


def native_evidence(book):
    wb = load_workbook(book, read_only=False, data_only=False)
    ws = wb.active
    try:
        orig = {c.coordinate: c for row in ws.iter_rows() for c in row if c.value is not None}
        hdrs = [
            m.groups()
            for c in orig.values()
            if (
                m := re.search(
                    r"row headers? in column ([A-Z]+) and column headers? in rows? (\d+) (?:through|to) (\d+)",
                    str(c.value),
                    re.I,
                )
            )
        ]
        assert len(hdrs) == 1
        key, first, last = hdrs[0]
        key = key.upper()
        first = int(first)
        last = int(last)
        merges = {}
        spans = {}
        for area in ws.merged_cells.ranges:
            left, top, right, bottom = area.bounds
            top_left = ws.cell(top, left).coordinate
            spans[top_left] = str(area)
            if top >= first and bottom <= last:
                for row in range(top, bottom + 1):
                    for col in range(left, right + 1):
                        merges[row, col] = top_left
        width = max([c.column for c in orig.values() if first <= c.row <= last] + [col for _, col in merges])
        paths = {}
        for col in range(1, width + 1):
            out = []
            for row in range(first, last + 1):
                ref = merges.get((row, col), get_column_letter(col) + str(row))
                if ref not in orig:
                    continue
                c = orig[ref]
                step = {"range": spans.get(ref, ref), "text": underlying(c)}
                if not out or out[-1] != step:
                    out.append(step)
            assert out
            paths[get_column_letter(col)] = out
        leaves = defaultdict(list)
        for col, trail in paths.items():
            leaves[trail[-1]["text"]].append(col)
        byrow = defaultdict(list)
        for c in orig.values():
            byrow[c.row].append(c)
        context = []
        groups = defaultdict(list)
        sparse = markers = 0
        projected = (book.parent.parent / "corpus" / (book.name + ".md")).read_bytes()
        lines = projected.decode().splitlines()
        for n, row in sorted(byrow.items()):
            native_line = " | ".join(
                f"{spans.get(c.coordinate, c.coordinate)}={json.dumps(underlying(c), ensure_ascii=False)}" for c in row
            )
            assert lines[n - 1] == native_line, (book.name, n)
            first_cell = row[0]
            text = underlying(first_cell)
            if n < first and len(row) == 1 and "row headers in" not in text.lower():
                role = "title"
            elif len(row) == 1 and text.casefold().startswith("release date:"):
                role = "date"
            else:
                role = None
            if role:
                context.append(
                    {"role": role, "row": n, "cells": {spans.get(first_cell.coordinate, first_cell.coordinate): text}}
                )
            if n <= last or len(row) < 2 or key + str(n) not in orig:
                continue
            label = underlying(orig[key + str(n)])
            values = {}
            for col, trail in paths.items():
                addr = col + str(n)
                v = underlying(orig[addr]) if addr in orig else None
                sparse += v is None
                markers += v in ("(X)", "-", "—")
                values[col] = {"address": addr, "value": v, "headerPath": trail}
            groups[key_text(label)].append(
                {
                    "nativeRow": n,
                    "citation": f"{book.name}.md:L{n}-L{n}",
                    "rowLabel": {"address": key + str(n), "value": label},
                    "values": values,
                }
            )
        data = {
            "workbook": book.name,
            "workbookSHA256": sha(book.read_bytes()),
            "worksheet": ws.title,
            "snapshot": book.name + ".md",
            "sourceSHA256": sha(projected),
        }
        return (
            groups,
            context,
            data,
            {
                "headerLevels": last - first + 1,
                "columns": width,
                "physicalBlankCells": sparse,
                "printedUnavailableOrRoundedMarkers": markers,
                "samePrintedLeafUnderDifferentColumns": {s: v for s, v in leaves.items() if len(v) > 1},
            },
        )
    finally:
        wb.close()


def storage(store):
    groups = defaultdict(list)
    for body in store.db.execute("SELECT body FROM item"):
        raw = body[0]
        groups[json.loads(raw)["kind"]].append(len(raw))
    return {
        "items": sum(map(len, groups.values())),
        "serializedItemBytes": sum(sum(v) for v in groups.values()),
        "sqliteFileBytes": store.path.stat().st_size,
        "byKind": {k: {"items": len(v), "bytes": sum(v), "maximumBytes": max(v)} for k, v in groups.items()},
    }


def verify(books, stores):
    records = {}
    set_digest = hashlib.sha256()
    labels = Counter()
    for name, path in books.items():
        groups, ctx, src, counts = native_evidence(path)
        total_rows = sum(map(len, groups.values()))
        slots = total_rows * counts["columns"]
        for key, rows in sorted(groups.items()):
            left, right = (stores[m].get(name, key) for m in MODES)
            assert left == right
            assert left["context"] == ctx and left["source"] == src and left["matches"] == rows, (name, key)
            set_digest.update(packed(left).encode())
            labels[key] += 1
        records[name] = {
            **counts,
            "bodyRows": total_rows,
            "bodyCells": slots,
            "distinctRowKeys": len(groups),
            "keysWithMultipleNativeRows": sum(len(v) > 1 for v in groups.values()),
            "originalBytes": path.stat().st_size,
            **src,
        }
    return {
        "workbooks": records,
        "identicalReconstructedPacketSHA256": set_digest.hexdigest(),
        "rowQueriesVerified": sum(labels.values()),
        "physicalBodyRows": sum(x["bodyRows"] for x in records.values()),
        "physicalCellSlots": sum(x["bodyCells"] for x in records.values()),
        "keysSharedAcrossRevisions": sum(n > 1 for n in labels.values()),
        "allRowColumnsAndPhysicalPathsEqual": True,
    }


def timing(dbs, workload, packet_hashes, *, fresh, cache, repeats):
    collected = {m: {"ms": [], "reads": Counter(), "bytes": [], "hits": [], "misses": []} for m in MODES}
    stores = {} if fresh else {m: WorksheetStore(db, header_cache=cache) for m, db in dbs.items()}
    for s in stores.values():
        for name, key in workload:
            s.get(name, key)
    try:
        for rep in range(repeats):
            order = list(workload)
            random.Random(SEED + rep).shuffle(order)
            for i, (name, key) in enumerate(order):
                for mode in MODES if (i + rep) % 2 == 0 else reversed(MODES):
                    start = perf_counter_ns()
                    s = WorksheetStore(dbs[mode], header_cache=cache) if fresh else stores[mode]
                    q = s.get(name, key)
                    if fresh:
                        s.close()
                    elapsed = (perf_counter_ns() - start) / 1e6
                    assert sha(packed(q).encode()) == packet_hashes[name, key]
                    out = collected[mode]
                    out["ms"].append(elapsed)
                    out["reads"].update(s.last_reads)
                    out["bytes"].append(s.last_bytes)
                    out["hits" if q["matches"] else "misses"].append(sum(s.last_reads.values()))
    finally:
        for s in stores.values():
            s.close()
    return {
        k: {
            "ms": stats(v["ms"]),
            "logicalItemReadsByKind": v["reads"],
            "meanSourceItemBytesRead": round(sum(v["bytes"]) / len(v["bytes"]), 1),
            "pointReadsPerHit": dict(Counter(v["hits"])),
            "pointReadsPerMiss": dict(Counter(v["misses"])),
        }
        for k, v in collected.items()
    }


def cold_process(dbs, workload, hashes):
    times = {m: [] for m in MODES}
    for i, (name, key) in enumerate(workload):
        for m in MODES if i % 2 == 0 else reversed(MODES):
            start = perf_counter_ns()
            data = subprocess.check_output(
                [sys.executable, "-m", "fli_demo.worksheet_store", "get", str(dbs[m]), name, key]
            )
            times[m].append((perf_counter_ns() - start) / 1e6)
            assert sha(packed(json.loads(data)["evidence"]).encode()) == hashes[name, key]
    return {m: stats(v) for m, v in times.items()}


def excerpts(store):
    name = "census25-chg.xlsx"
    s = store.get(name, "South Dakota", columns=["P", "R"])
    r = s["revision"]
    pk = store.partition(name)
    row = store.read_item(pk, item_id(r, "south dakota"), "rows")
    h = store.read_item(pk, row["headerId"], "headers")
    refs = {a for c in ["P", "R"] for a in h["columns"][c]}
    return {
        "rowItem": row,
        "headerItemExcerpt": {
            **{k: h[k] for k in ("pk", "id", "kind", "revision", "keyColumn", "context")},
            "columns": {c: h["columns"][c] for c in ("P", "R")},
            "labels": {c: h["labels"][c] for c in sorted(refs)},
        },
        "reconstructedRequestedCells": s,
    }


def run(args):
    books = {p.name: p for folder in FOLDERS for p in sorted((folder / "originals").glob("*.xlsx"))}
    assert len(books) == 6
    args.workdir.mkdir(exist_ok=True, parents=True)
    dbs = {m: args.workdir / (m + ".sqlite") for m in MODES}
    if any(p.exists() for p in dbs.values()):
        raise FileExistsError("Choose a fresh work directory for the measurement")
    for m, db in dbs.items():
        w = WorksheetStore.create(db, m)
        try:
            for path in books.values():
                w.publish(path)
            w.db.execute("VACUUM")
        finally:
            w.close()
    stores = {m: WorksheetStore(p) for m, p in dbs.items()}
    try:
        sizes = {m: storage(s) for m, s in stores.items()}
        audit = verify(books, stores)
        samples = excerpts(stores["shared"])
        work = [(name, key) for name in sorted(books) for key in LABELS]
        hashes = {}
        for name, key in work:
            a, b = (s.get(name, key) for s in stores.values())
            assert a == b
            hashes[name, key] = sha(packed(a).encode())
    finally:
        for s in stores.values():
            s.close()
    cold = timing(dbs, work, hashes, fresh=True, cache=True, repeats=6)
    uncached = timing(dbs, work, hashes, fresh=False, cache=False, repeats=18)
    warm = timing(dbs, work, hashes, fresh=False, cache=True, repeats=18)
    process = cold_process(dbs, [(name, key) for name, key in work if key in ("South Dakota", "Nonesuch")], hashes)
    return {
        "source": (
            "Six complete published Census workbooks. Original bytes and the full line projections "
            "remain separate common source material."
        ),
        "layouts": sizes,
        "verification": audit,
        "samples": samples,
        "workload": {
            "documents": sorted(books),
            "labels": LABELS,
            "queriesPerPass": len(work),
            "seed": SEED,
            "warmup": (
                "Operating system cache warm throughout. Long-lived connections pre-read the workload once. "
                "All timed modes and calls are sequential, alternating layout order."
            ),
            "counts": (
                "Logical application item gets count the active pointer, keyed row (also a miss), and "
                "optional shared header. The local database config read on connection open is common and "
                "excluded."
            ),
            "ms": (
                "Wall milliseconds. Fresh-connection timing includes opening and closing SQLite. "
                "Fresh-process timing includes interpreter, CLI serialization and process exit."
            ),
        },
        "freshConnection": cold,
        "longLivedWithoutHeaderCache": uncached,
        "longLivedWithHeaderCache": warm,
        "freshProcess": process,
        "originalXLSXBytesCommon": sum(p.stat().st_size for p in books.values()),
        "sourceProjectionBytesCommon": sum(
            (p.parent.parent / "corpus" / (p.name + ".md")).stat().st_size for p in books.values()
        ),
        "implementationSHA256": sha((ROOT / "src/fli_demo/worksheet_store.py").read_bytes()),
        "modelCalls": 0,
        "azureSpend": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = run(args)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["verification"]["physicalBodyRows"], "physical rows verified")


if __name__ == "__main__":
    main()
