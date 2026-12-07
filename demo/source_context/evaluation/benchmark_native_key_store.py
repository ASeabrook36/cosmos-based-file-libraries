"""Audit every GSA identifier, compare process reopen and warm lookup, and count logical point reads."""

import argparse
import json
import random
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from fli_demo.native_key_records import NativePlan, cells, key_id
from fli_demo.native_key_store import KeyStore
from fli_demo.native_source import load_map, sha
from fli_demo.native_source_audit import underlying
from fli_demo.table_lookup_mcp import FamilyLibrary


def summary(xs):
    values = sorted(xs)
    return {
        "n": len(xs),
        "p50": round(statistics.median(values), 4),
        "p95": round(values[min(len(values) - 1, int(0.95 * len(values)))], 4),
        "max": round(max(values), 4),
    }


def oracle(originals, native):
    # These are the publisher's actual identifier columns in the four native workbooks.
    targets = {
        "rates26.xlsx": ("ID",),
        "rates27.xlsx": (),
        "zip26.xlsx": ("DestinationID", "Zip"),
        "zip27.xlsx": ("DestinationID", "ZIP"),
    }
    expected = defaultdict(list)
    row_values = {}
    total = Counter()
    for filename, ids in targets.items():
        name = filename + ".md"
        m = load_map(native, name)
        assert m["selection"] == "complete" and m["sourceSHA256"] == sha((originals / filename).read_bytes())
        if not ids:
            continue
        book = load_workbook(originals / filename, read_only=True)
        try:
            sheet = book[m["sheet"]]
            ranges = {
                xl + n - lo: (n, left, right)
                for lo, hi, xl, left, right, role, _ in m["ranges"]
                if role == "data"
                for n in range(lo, hi + 1)
            }
            header = next(r for r in m["ranges"] if r[5] == "header")
            head_cells = next(sheet.iter_rows(min_row=header[2], max_row=header[2]))
            labels = tuple(underlying(c) for c in head_cells[header[3] - 1 : header[4]])
            indices = {h: labels.index(h) for h in ids}
            year_col = labels.index("FiscalYear") if "FiscalYear" in labels else None
            for native_n, cells in enumerate(sheet.iter_rows(min_row=header[2] + 1), header[2] + 1):
                if native_n not in ranges:
                    assert all(c.value is None or not str(c.value).strip() for c in cells)
                    continue
                n, left, right = ranges[native_n]
                vals = tuple(underlying(c) for c in cells[left - 1 : right])
                assert len(vals) == len(labels)
                year = int(vals[year_col]) if year_col is not None else 2026
                cite = f"{name}:L{n}-L{n}"
                row_values[cite] = (
                    labels,
                    vals,
                    filename,
                    m["sheet"],
                    f"{get_column_letter(left)}{native_n}:{get_column_letter(right)}{native_n}",
                    f"{name}:L{header[0]}-L{header[0]}",
                    m["sourceSHA256"],
                )
                total["physicalDataRows"] += 1
                total["nativeCells"] += len(vals)
                for field, i in indices.items():
                    value = vals[i].strip().casefold()
                    if not value:
                        continue
                    expected[field.casefold(), value, year].append(cite)
                    if field.casefold() == "zip" and value.startswith("0"):
                        total["dataRowsWithLeadingZeroZIP"] += 1
        finally:
            book.close()
    return expected, row_values, total


def verify(store, expected, rows):
    counts = Counter()
    all_scoped = set()
    unscoped = defaultdict(list)
    logical = Counter()
    for (field, value, _year), refs in expected.items():
        unscoped[field, value, None].extend(refs)
    for scope, work in (("scoped", expected), ("allYears", unscoped)):
        for (field, value, year), refs in sorted(work.items()):
            offset = 0
            rid = None
            got = []
            while True:
                p = store.lookup(field, value, fiscal_year=year, agent="audit", offset=offset, expected_result=rid)
                m = p["match"]
                assert m["matchedRows"] == len(refs) and not m["matchesWithoutVerifiedFiscalYear"]
                assert m["complete"] == (offset == 0 and len(refs) <= 8)
                assert not m["includesSampledSnapshot"]
                lookup = {s["citation"]: s for s in p["sources"]}
                for b, r in zip(p["boundCells"], m["rows"], strict=True):
                    rref = b["rowCitation"]
                    labels, vals, file, sheet, addr, header, orig_sha = rows[rref]
                    assert r["rowCitation"] == rref and r["columnsCitation"] == b["columnsCitation"] == header
                    native = lookup[rref]["nativeLocation"]
                    assert (native["sourceFile"], native["sheet"], native["range"], native["sourceSHA256"]) == (
                        file,
                        sheet,
                        addr,
                        orig_sha,
                    )
                    assert lookup[header]["nativeLocation"]["role"] == "header"
                    assert [(c["column"], c["label"], c["value"]) for c in b["cells"]] == [
                        (i, h, v) for i, (h, v) in enumerate(zip(labels, vals, strict=True), 1)
                    ]
                    got.append(rref)
                    if scope == "scoped":
                        all_scoped.add(rref)
                    counts["verifiedBoundCellsAcrossAllKeysAndScopes"] += len(vals)
                logical.update(store.last_reads)
                counts[scope + "PageQueries"] += 1
                if m["nextOffset"] is None:
                    break
                offset = m["nextOffset"]
                rid = m["resultId"]
            assert got == sorted(refs, key=lambda r: (r.rsplit(":L", 1)[0], int(r.rsplit("-L", 1)[1])))
            counts[scope + "Keys"] += 1
    queryable = {ref for refs in expected.values() for ref in refs}
    assert all_scoped == queryable
    # The GSA master includes a default CONUS policy row whose printed ID cell is empty.
    # Verify preserved native cells directly without inventing an identifier for this row.
    unkeyed = rows.keys() - queryable
    verified_unkeyed = set()
    for source in {rows[ref][2] for ref in unkeyed}:
        head = store._head(source)
        for (loc,) in store.db.execute("SELECT id FROM exact_item WHERE doc=? AND id LIKE 's:%'", (source,)):
            sheet = head["sheets"][int(loc.split(":")[1])]
            for line, native_row, text in store._record(source, head["generation"], loc):
                ref = f"{sheet['snapshot']}:L{line}-L{line}"
                if ref in unkeyed:
                    labels, vals, _, original_sheet, addr, *_ = rows[ref]
                    assert tuple(cells(text)) == vals and sheet["labels"] == list(labels)
                    assert original_sheet == sheet["sheet"] and addr.startswith(f"A{native_row}:")
                    verified_unkeyed.add(ref)
    assert verified_unkeyed == unkeyed
    counts["nativeRowsWithoutPrintedKeyVerifiedDirectly"] = len(verified_unkeyed)
    return {**dict(counts), "uniqueOriginalDataRowsVisited": len(all_scoped), "logicalReadsAcrossAudit": dict(logical)}


def cold(root, native, n):
    runs = {"persisted": [], "fullTable": []}
    for i in range(n):
        for which in ("persisted", "fullTable") if i % 2 == 0 else ("fullTable", "persisted"):
            args = (
                [
                    "-m",
                    "fli_demo.native_key_cli",
                    "--store",
                    str(root),
                    "--library",
                    "gsa",
                    "lookup",
                    "ZIP",
                    "00501",
                    "--fiscal-year",
                    "2026",
                    "--agent",
                    "audit",
                ]
                if which == "persisted"
                else [
                    "-m",
                    "fli_demo.table_lookup_mcp",
                    "--corpus",
                    str(native / "corpus"),
                    "--arm",
                    "family",
                    "--field",
                    "ZIP",
                    "--value",
                    "00501",
                    "--fiscal-year",
                    "2026",
                ]
            )
            t = time.perf_counter_ns()
            out = subprocess.run([sys.executable, *args], check=True, capture_output=True)
            ms = (time.perf_counter_ns() - t) / 1e6
            r = json.loads(out.stdout)
            assert r["match"]["matchedRows"] == 1 and r["boundCells"][0]["cells"][5]["value"] == "00501"
            runs[which].append(ms)
    return {k: {"milliseconds": summary(v), "samples": v} for k, v in runs.items()}


def run(args):
    start = time.perf_counter()
    st = KeyStore.create(args.store, "gsa")
    try:
        meta = json.loads((args.library / "provenance/manifest.json").read_bytes())
        writes = {}
        for name in sorted(meta["originals"]):
            t = time.perf_counter()
            plan = NativePlan.build(args.library, name, args.originals)
            prepared = time.perf_counter() - t
            t = time.perf_counter()
            result = st.publish(name, plan)
            writes[name] = {
                **result,
                "prepareSeconds": round(prepared, 4),
                "commitSeconds": round(time.perf_counter() - t, 4),
            }
            assert result["changed"]
        build = time.perf_counter() - start
        st.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db_bytes = st.store.path.stat().st_size
        storage = {
            r[0]: {"records": r[1], "serializedPayloadBytes": r[2], "largestSerializedRecordBytes": r[3]}
            for r in st.db.execute(
                "SELECT CASE WHEN id LIKE 's:%' THEN 'nativeSourcePages' WHEN length(id)=66 THEN 'keyHeads' "
                "ELSE 'overflowPostings' END as n,count(*),sum(length(data)),max(length(data)) "
                "FROM exact_item GROUP BY n"
            )
        }
        for table in ("exact_catalog", "exact_document"):
            n, b, top = st.db.execute(f"SELECT count(*),sum(length(data)),max(length(data)) FROM {table}").fetchone()
            storage[table] = {"records": n, "serializedPayloadBytes": b, "largestSerializedRecordBytes": top}
        ex_id = key_id("zip", "00501", 0)
        example = json.loads(
            st.db.execute(
                "SELECT data FROM exact_item WHERE doc=? AND generation=1 AND id=?", ("zip26.xlsx", ex_id)
            ).fetchone()[0]
        )
        expected, rows, original_stats = oracle(args.originals, args.library)
        t = time.perf_counter()
        audit = verify(st, expected, rows)
        audit_seconds = time.perf_counter() - t
        randomizer = random.Random(20261203)
        keys = randomizer.sample(sorted(k for k in expected if k[0] == "zip"), args.warm)
        t = time.perf_counter()
        legacy = FamilyLibrary(args.library / "corpus", "family")
        old_build = time.perf_counter() - t
        local_db_bytes = (
            legacy.db.execute("PRAGMA page_count").fetchone()[0] * legacy.db.execute("PRAGMA page_size").fetchone()[0]
        )
        times = {"persisted": [], "fullTable": []}
        reads = []
        raw_trim = 0
        try:
            for i, (field, value, year) in enumerate(keys):
                pair = {}
                for arm in ("persisted", "fullTable") if i % 2 == 0 else ("fullTable", "persisted"):
                    t = time.perf_counter_ns()
                    if arm == "persisted":
                        result = st.lookup(field, value, fiscal_year=year, agent="audit")
                        bound = result["boundCells"]
                    else:
                        result = legacy.lookup(field, value, fiscal_year=year)
                        bound = legacy.keys.bound_values(result)
                    times[arm].append((time.perf_counter_ns() - t) / 1e6)
                    pair[arm] = bound
                    if arm == "persisted":
                        reads.append(dict(st.last_reads))
                for a, b in zip(pair["persisted"], pair["fullTable"], strict=True):
                    assert a["rowCitation"] == b["rowCitation"] and a["columnsCitation"] == b["columnsCitation"]
                    for x, y in zip(a["cells"], b["cells"], strict=True):
                        assert (
                            x["label"] == y["label"] and x["column"] == y["column"] and x["value"].strip() == y["value"]
                        )
                        raw_trim += x["value"] != y["value"]
        finally:
            legacy.db.close()
        first = []
        for _ in range(50):
            t = time.perf_counter_ns()
            reopened = KeyStore(args.store, "gsa")
            try:
                reopened.lookup("ZIP", "00501", fiscal_year=2026, agent="audit")
            finally:
                reopened.close()
            first.append((time.perf_counter_ns() - t) / 1e6)
        impl = Path(__file__).resolve().parents[3] / "src/fli_demo"
        measured_code = [*sorted(impl.glob("native_key_*.py")), Path(__file__).resolve()]
        payload = {
            "implementationSHA256": {f.name: sha(f.read_bytes()) for f in measured_code},
            "sourceManifestSHA256": sha((args.library / "provenance/manifest.json").read_bytes()),
            "originalCounts": dict(original_stats),
            "verified": audit,
            "fullNativeOracleSeconds": round(audit_seconds, 3),
            "ingestSeconds": round(build, 4),
            "ingestByDocument": writes,
            "persistedPhysicalDBBytes": db_bytes,
            "persistedRecordStorage": storage,
            "fullTableBuildSeconds": round(old_build, 4),
            "fullTableFTSLogicalBytes": local_db_bytes,
            "pairedWarmMillis": {k: summary(v) for k, v in times.items()},
            "warmReadCounts": {k: summary([r.get(k, 0) for r in reads]) for k in sorted({k for r in reads for k in r})},
            "knownSourceLeadingOrTrailingWhitespaceDifferencesInPairedCells": raw_trim,
            "existingProcessFreshConnectionAndLookupMs": summary(first),
            "freshProcessFirstLookup": cold(args.store, args.library, args.processes),
            "exampleKeyRecord": example,
            "azureRequests": 0,
            "modelCalls": 0,
            "method": "Fresh OS processes launch local CLIs, include Python imports and response serialization, "
            "and use the OS file cache. Warm calls use open local connections and return labeled cells. "
            "The full-table warm reader uses its in-memory Python postings, with zero durable point reads after "
            "the process-wide rebuild. SQLite file bytes include the persistent records and its indexes. "
            "Existing FTS bytes exclude its Python dictionaries. Logical item reads are local operations; "
            "no hosted latency, consistency or request charge was measured.",
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        print("Validated", len(rows), "native rows;", payload["pairedWarmMillis"], flush=True)
    finally:
        st.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("originals", "library", "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    p.add_argument("--warm", type=int, default=1000)
    p.add_argument("--processes", type=int, default=7)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        a.store = Path(tmp)
        run(a)
