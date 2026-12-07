"""Compare every scoped exact ZIP lookup in the complete GSA matrices with the original Excel rows."""

import argparse
import json
import platform
import resource
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

from fli_demo.native_source import load_map, sha
from fli_demo.table_lookup_mcp import FamilyLibrary


def run(originals, library):
    expected = defaultdict(list)
    labels = {}
    for year in (2026, 2027):
        filename = f"zip{year % 100}.xlsx"
        mapping = load_map(library, filename + ".md")
        if sha((originals / filename).read_bytes()) != mapping["sourceSHA256"] or mapping["selection"] != "complete":
            raise ValueError("Scale check requires both complete pinned original ZIP matrices")
        row_lines = {r[2] + i: r[0] + i for r in mapping["ranges"] if r[5] == "data" for i in range(r[1] - r[0] + 1)}
        book = load_workbook(originals / filename, read_only=True)
        try:
            sheet = book[mapping["sheet"]]
            rows = iter(sheet.values)
            fields = next(rows)
            labels[year] = list(fields)
            for n, values in enumerate(rows, 2):
                key = values[5]
                if values[6] != year or not isinstance(key, str) or len(key) != 5:
                    raise ValueError("Unexpected physical ZIP record")
                expected[year, key].append((row_lines[n], tuple("" if v is None else str(v).strip() for v in values)))
        finally:
            book.close()
    corpus = library / "corpus"
    t = time.perf_counter()
    lib = FamilyLibrary(corpus, "family")
    elapsed_build = time.perf_counter() - t
    db_bytes = lib.db.execute("PRAGMA page_size").fetchone()[0] * lib.db.execute("PRAGMA page_count").fetchone()[0]
    counts = Counter()
    times = []
    for (year, key), expected_rows in expected.items():
        start = time.perf_counter_ns()
        output = lib.lookup("ZIP", key, fiscal_year=year)
        bound = lib.keys.bound_values(output)
        times.append((time.perf_counter_ns() - start) / 1e6)
        match = output["match"]
        assert match["complete"] and match["nextOffset"] is None and match["matchedRows"] == len(expected_rows)
        pairs = {r["rowCitation"]: r for r in bound}
        for line, values in expected_rows:
            filename = f"zip{year % 100}.xlsx.md"
            cells = pairs[f"{filename}:L{line}-L{line}"]["cells"]
            assert [(c["column"], c["label"], c["value"]) for c in cells] == [
                (j, h, v) for j, (h, v) in enumerate(zip(labels[year], values, strict=True), 1)
            ]
            counts["checkedRows"] += 1
            counts["boundCells"] += len(cells)
        counts[f"keysWith{len(expected_rows)}Rows"] += 1
    times.sort()
    cross_year = Counter()
    for key in sorted({key for _, key in expected}):
        records = {
            f"zip{year % 100}.xlsx.md:L{line}-L{line}" for year in (2026, 2027) for line, _ in expected[year, key]
        }
        packet = lib.lookup("ZIP", key)
        match = packet["match"]
        assert match["fiscalYear"] is None and match["complete"] and match["nextOffset"] is None
        assert match["matchedRows"] == len(records)
        assert {r["rowCitation"] for r in match["rows"]} == records
        cross_year[len(records)] += 1
    return {
        "completeOriginalRows": dict(counts),
        "scopedQueries": len(times),
        "unscopedQueries": sum(cross_year.values()),
        "unscopedRowsPerZIP": dict(sorted(cross_year.items())),
        "buildSeconds": round(elapsed_build, 3),
        "sqliteLogicalBytes": db_bytes,
        "lookupBoundMs": {
            "p50": statistics.median(times),
            "p95": times[int(0.95 * len(times))],
            "p99": times[int(0.99 * len(times))],
            "max": max(times),
        },
        "sourceMarkdownBytes": sum(p.stat().st_size for p in corpus.glob("*.md")),
        "snapshotMapBytes": sum(p.stat().st_size for p in (library / "provenance").glob("*.json.gz")),
        "processPeakRSSBytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1 if platform.system() == "Darwin" else 1024),
        "memoryScope": "Includes independent Excel oracle and the entire five-file local retriever and SQLite indexes.",
        "frozenSourceManifestSHA256": sha((library / "provenance/manifest.json").read_bytes()),
        "platform": platform.platform(),
        "queryTimingScope": "Warm in-process exact lookup and labeled cells, with no model or network.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.originals, args.library), indent=2))
