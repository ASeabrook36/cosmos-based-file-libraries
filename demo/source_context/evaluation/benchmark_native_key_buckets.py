"""Compare exact native per-key and bounded-bucket layouts with identical rows and response bytes."""

import argparse
import json
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from benchmark_native_key_store import oracle, summary, verify

from fli_demo.native_key_buckets import BucketStore, SmallBucketStore
from fli_demo.native_key_records import NativePlan
from fli_demo.native_key_store import KeyStore
from fli_demo.native_source import sha

LAYOUTS = {"per-key": KeyStore, "buckets256": BucketStore, "buckets4096": SmallBucketStore}


class MeterCursor:
    def __init__(self, cursor, meter, field):
        self.cursor = cursor
        self.meter = meter
        self.field = field

    def fetchone(self):
        row = self.cursor.fetchone()
        if row:
            self.meter[self.field] += len(row["data"])
        return row


class MeteredConnection:
    """Count serialized item bytes delivered by successful local point reads; retain the real SQLite query."""

    def __init__(self, connection):
        self.connection = connection
        self.tally = Counter()

    def execute(self, sql, *args):
        cur = self.connection.execute(sql, *args)
        if sql.startswith("SELECT digest,data FROM exact_item"):
            return MeterCursor(cur, self.tally, "immutableItem")
        if sql.startswith("SELECT data FROM exact_document"):
            return MeterCursor(cur, self.tally, "documentPointer")
        if sql.startswith("SELECT data FROM exact_catalog"):
            return MeterCursor(cur, self.tally, "routingCatalog")
        return cur

    def __getattr__(self, name):
        return getattr(self.connection, name)


def footprint(store):
    store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    count, bytes_, largest = store.db.execute(
        "SELECT count(*), sum(length(data)), max(length(data)) FROM exact_item"
    ).fetchone()
    buckets = store.db.execute(
        "SELECT count(*),sum(length(data)),max(length(data)) FROM exact_item WHERE id LIKE 'b:%'"
    ).fetchone()
    return {
        "immutableItemCount": count,
        "immutableSerializedBytes": bytes_,
        "largestItemBytes": largest,
        "bucketCount": buckets[0],
        "serializedBucketBytes": buckets[1] or 0,
        "largestBucketBytes": buckets[2] or 0,
        "physicalDatabaseBytes": store.store.path.stat().st_size,
    }


def benchmark(native, originals, root, n):
    inputs = json.loads((native / "provenance/manifest.json").read_bytes())
    plans = {f: NativePlan.build(native, f, originals) for f in sorted(inputs["originals"])}
    expected, rows, native_counts = oracle(originals, native)
    stores = {}
    report = {}
    try:
        for name, cls in LAYOUTS.items():
            t = time.perf_counter()
            s = stores[name] = cls.create(root, "gsa")
            for f, plan in plans.items():
                s.publish(f, plan)
            report[name] = {"writePreparedPlansSeconds": round(time.perf_counter() - t, 4), **footprint(s)}
            if name != "per-key":
                t = time.perf_counter()
                report[name]["originalWorkbookVerification"] = verify(s, expected, rows)
                report[name]["verificationSeconds"] = round(time.perf_counter() - t, 3)
        meters = {}
        for key, s in stores.items():
            meters[key] = MeteredConnection(s.db)
            s.db = s.store.db = meters[key]
        r = random.Random(20261203)
        draw = r.sample(sorted(k for k in expected if k[0] == "zip"), 1000)
        scenarios = {
            "scopedZIP": draw,
            "unscopedZIP": [(f, v, None) for f, v, _ in draw[:250]],
            "frequentFirstPage": [
                ("destinationid", v, None)
                for v in sorted(
                    {v for (f, v, _year), refs in expected.items() if f == "destinationid" and len(refs) > 8}
                )[:100]
            ],
            "missingZIP": [("zip", s, 2026) for s in ("00000", "00001", "ABCDE")],
        }
        for scenario, qs in scenarios.items():
            times = defaultdict(list)
            sizes = defaultdict(list)
            reads = defaultdict(list)
            for f, v, y in qs:
                order = list(stores)
                r.shuffle(order)
                reference = None
                for name in order:
                    s = stores[name]
                    tally = meters[name].tally
                    tally.clear()
                    t = time.perf_counter_ns()
                    packet = s.lookup(f, v, fiscal_year=y, agent="audit")
                    times[name].append((time.perf_counter_ns() - t) / 1e6)
                    sizes[name].append(sum(tally.values()))
                    reads[name].append(sum(s.last_reads.values()))
                    if reference is None:
                        reference = packet
                    else:
                        assert packet == reference
            for name in stores:
                report[name].setdefault("matchedRequests", {})[scenario] = {
                    "warmMs": summary(times[name]),
                    "serializedItemBytesPerCall": summary(sizes[name]),
                    "logicalPointReads": summary(reads[name]),
                }
        matrix = defaultdict(list)
        for _ in range(n):
            order = list(stores)
            r.shuffle(order)
            for name in order:
                t = time.perf_counter_ns()
                out = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "fli_demo.native_key_cli",
                        "--store",
                        str(root),
                        "--library",
                        "gsa",
                        "--layout",
                        name,
                        "lookup",
                        "ZIP",
                        "00501",
                        "--fiscal-year",
                        "2026",
                        "--agent",
                        "audit",
                    ],
                    check=True,
                    capture_output=True,
                )
                matrix[name].append((time.perf_counter_ns() - t) / 1e6)
                assert json.loads(out.stdout)["boundCells"][0]["cells"][5]["value"] == "00501"
        for name in stores:
            report[name]["freshProcessLookupMs"] = summary(matrix[name])
        return {
            "sourceManifestSHA256": sha((native / "provenance/manifest.json").read_bytes()),
            "nativePhysicalScope": dict(native_counts),
            "layouts": report,
            "method": "Both bucket layouts replay every scoped and year-unrestricted identifier and all "
            "native source cells against independently opened original workbooks. Interleaved warm scenarios "
            "also require exactly the same result packet across all three layouts. Local logical reads "
            "include the library ACL gate. Byte accounting includes existing JSON records returned under the "
            "catalog/document/identifier/source-page lookups. It excludes the library ACL row, failed reads, "
            "SQLite page/index overhead and wire costs. Fresh-process timings include imports and cached-file "
            "reads. Ingest timings start with the same previously verified in-memory import plans.",
            "modelCalls": 0,
            "azureRequests": 0,
        }
    finally:
        for s in stores.values():
            s.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("library", "originals", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--processes", type=int, default=7)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as root:
        result = benchmark(a.library, a.originals, Path(root), a.processes)
    repo = Path(__file__).resolve().parents[3]
    files = sorted((repo / "src/fli_demo").glob("native_key_*.py")) + [
        Path(__file__).resolve(),
        Path(__file__).with_name("benchmark_native_key_store.py"),
    ]
    result["implementationSHA256"] = {f.name: sha(f.read_bytes()) for f in files}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print({k: (v["physicalDatabaseBytes"], v["immutableItemCount"]) for k, v in result["layouts"].items()})
