"""Exercise local original-source search during repeated publication, retirement and reconnection."""

import argparse
import hashlib
import json
import math
import os
import random
import resource
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from fli.errors import ApiError
from fli_demo.context_projection import Projection

LIBRARIES = ("violet-library", "copper-library")
ROOT = Path(__file__).resolve().parents[2]


def hashes():
    paths = [Path(__file__), *sorted((ROOT / "src/fli_demo").glob("context_projection*.py"))]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def body(lib, index, generation):
    name = f"folio-{index:04d}"
    cycled = (19 * index + 13 * generation) % 89 + 1
    if index % 8 == 0:
        lines = [
            f"# {lib} circulation ledger",
            f"Edition {generation}.",
            "## Governing editions",
            "| Instrument | Effective from | Clock | Status |",
            "| --- | --- | --- | --- |",
        ]
        lines += [
            f"| [Station {d}](folio-{d:04d}.md) | 2026-11-{(d + generation) % 28 + 1:02d} "
            f"| receipt counter {cycled} | adopted |"
            for d in range(index + 1, index + 8)
        ]
    else:
        lines = [
            f"# {lib} station {index}",
            f"Standing edition {generation}.",
            "## Handover",
            "",
            f"The ceramic ticket for {name} must be taken to desk {cycled}.",
            "",
            "### Counts and times",
            "| Bin | Arrival | Transfer |",
            "| --- | --- | --- |",
        ]
        lines += [f"| {name} tray {d} | {d % 24:02d}:05 | position {cycled + d} |" for d in range(36)]
    return "\n".join(lines) + "\n"


def expected_packet(lib, packet):
    for h, row in zip(packet["handles"], packet["sources"], strict=True):
        assert h["libraryId"] == lib and row["document"] == h["documentId"]
        index = int(h["documentId"].removeprefix("folio-"))
        content = body(lib, index, h["generation"])
        assert h["sourceSHA256"] == row["source_sha256"] == hashlib.sha256(content.encode()).hexdigest()
        first, last = h["startLine"], h["endLine"]
        assert (first, last) == (row["start_line"], row["end_line"])
        assert row["text"] == "".join(content.splitlines(keepends=True)[first - 1 : last])


def percentile(data, p):
    return round(1000 * sorted(data)[max(0, math.ceil(len(data) * p) - 1)], 3) if data else None


class Measures:
    def __init__(self):
        self.lock = threading.Lock()
        self.counts = Counter()
        self.timings = defaultdict(list)

    def record(self, key, amount=1, seconds=None):
        with self.lock:
            self.counts[key] += amount
            if seconds is not None:
                self.timings[key].append(seconds)

    def report(self):
        with self.lock:
            return {
                "counts": dict(self.counts),
                "milliseconds": {
                    k: {
                        "median": round(1000 * statistics.median(v), 3),
                        "p95": percentile(v, 0.95),
                        "p99": percentile(v, 0.99),
                        "maximum": round(1000 * max(v), 3),
                    }
                    for k, v in self.timings.items()
                },
            }


def run(args):
    if args.work.exists() and any(args.work.iterdir()):
        raise ValueError("Use a fresh private directory for this run")
    args.work.mkdir(parents=True, exist_ok=True)
    initial_hash = hashes()
    metrics = Measures()
    for lib in LIBRARIES:
        st = Projection.create(args.work, lib, kind="personal", bound_agent=lib)
        for n in range(args.documents):
            doc = f"folio-{n:04d}"
            st.publish(doc, doc + ".md", body(lib, n, 1).encode())
        st.close()
    start = time.monotonic()
    start_utc = datetime.now(UTC)
    duration = (args.until - start_utc).total_seconds() if args.until else args.seconds
    if duration <= 0:
        raise ValueError("End time has passed")
    end = start + duration
    stop = threading.Event()

    def pause(seconds):
        stop.wait(min(max(0, end - time.monotonic()), seconds))

    def read(worker):
        rng = random.Random(823 + worker)
        store = None
        peer = None
        lib = LIBRARIES[worker % 2]
        other = LIBRARIES[(worker + 1) % 2]
        i = 0
        try:
            while time.monotonic() < end and not stop.is_set():
                cold = i % args.reconnect == 0
                if cold:
                    if store:
                        store.close()
                    if peer:
                        peer.close()
                    store = Projection(args.work, lib)
                    peer = Projection(args.work, other)
                    metrics.record("freshConnections")
                lookup = rng.randrange(args.documents)
                query = f"What circulation or ticket instruction applies to folio-{lookup:04d} station {lookup}?"
                t = time.monotonic()
                p = store.search(query, lib)
                metrics.record("coldSearch" if cold else "warmSearch", seconds=time.monotonic() - t)
                assert p["sources"] and p["rankedCount"] <= 3
                expected_packet(lib, p)
                metrics.record("sourceRanges", len(p["sources"]))
                metrics.record("contextRanges", len(p["sources"]) - p["rankedCount"])
                if i % 13 == 0:
                    pause(0.06)
                try:
                    t = time.monotonic()
                    actual = store.read_many(p["handles"], lib, library_revision=p["libraryRevision"])
                    assert actual == p["sources"]
                    metrics.record("exactRead", seconds=time.monotonic() - t)
                except ApiError as exc:
                    assert exc.code == "library_changed"
                    metrics.record("concurrentRevisionFences")
                if i % 25 == 0:
                    try:
                        peer.read_many(p["handles"][:1], other)
                    except ApiError as exc:
                        assert exc.code == "invalid_reference"
                        metrics.record("crossLibraryFences")
                    else:
                        raise AssertionError("Another library accepted this handle")
                    try:
                        store.search(query, other)
                    except ApiError as exc:
                        assert exc.code == "library_not_bound_to_agent"
                        metrics.record("personalLibraryFences")
                    else:
                        raise AssertionError("Another agent read a personal library")
                i += 1
                pause(args.interval)
        finally:
            if store:
                store.close()
            if peer:
                peer.close()

    def write(lib):
        st = Projection(args.work, lib)
        i = 0
        try:
            while time.monotonic() < end and not stop.is_set():
                index = (13 * i) % args.documents
                doc = f"folio-{index:04d}"
                p = st.manifest(doc, lib)
                generation = p["generation"]
                # This is a real, active handle, bound to a source interval before publication.
                first = st.search(f"folio-{index:04d} station {index}", lib)
                candidate = next((h for h in first["handles"] if h["documentId"] == doc), None)
                if i % 5 == 0:
                    assert st.retire(doc, expected_generation=generation)
                    metrics.record("retirements")
                    pause(0.025)
                updated = body(lib, index, generation + 1).encode()
                t = time.monotonic()
                result = st.publish(doc, doc + ".md", updated, expected_generation=generation)
                assert result["generation"] == generation + 1 and result["changed"]
                metrics.record("publication", seconds=time.monotonic() - t)
                if candidate:
                    try:
                        st.read_many([candidate], lib)
                    except ApiError as exc:
                        assert exc.code == "document_changed"
                        metrics.record("retiredHandleFences")
                    else:
                        raise AssertionError("A replaced generation stayed readable")
                unchanged = st.publish(doc, doc + ".md", updated, expected_generation=generation + 1)
                assert not unchanged["changed"]
                metrics.record("idempotentPublishes")
                i += 1
                pause(args.update_interval)
        finally:
            st.close()

    def receipt(state):
        usage = resource.getrusage(resource.RUSAGE_SELF)
        rss = usage.ru_maxrss if sys.platform == "darwin" else 1024 * usage.ru_maxrss
        return {
            "state": state,
            "startedUTC": start_utc.isoformat(),
            "observedUTC": datetime.now(UTC).isoformat(),
            "elapsedSeconds": round(time.monotonic() - start, 2),
            "requestedSeconds": round(duration, 2),
            "libraries": len(LIBRARIES),
            "documentsPerLibrary": args.documents,
            "readers": args.readers,
            "readerPauseSeconds": args.interval,
            "writerPauseSeconds": args.update_interval,
            "implementation": initial_hash,
            "maxRssBytes": rss,
            "cpuSeconds": round(usage.ru_utime + usage.ru_stime, 2),
            "azureSpendUSD": 0,
            **metrics.report(),
        }

    def save(path, state):
        tmp = path.with_suffix(".partial")
        tmp.write_text(json.dumps(receipt(state), indent=2) + "\n")
        os.replace(tmp, path)

    with ThreadPoolExecutor(max_workers=args.readers + 2) as pool:
        jobs = [pool.submit(read, i) for i in range(args.readers)] + [pool.submit(write, lib) for lib in LIBRARIES]
        try:
            while any(not j.done() for j in jobs):
                for j in jobs:
                    if j.done():
                        j.result()
                save(args.work / "heartbeat.json", "running")
                # The reading/writing cadence is measured independently of the checkpoint cadence.
                pause(min(30, max(0.1, duration / 4)))
            for j in jobs:
                j.result()
        except BaseException:
            stop.set()
            save(args.work / "heartbeat.json", "failed")
            raise
    assert initial_hash == hashes()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save(args.output, "completed")
    print(json.dumps(metrics.report()["counts"]), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    until = p.add_mutually_exclusive_group(required=True)
    until.add_argument("--until", type=datetime.fromisoformat)
    until.add_argument("--seconds", type=float)
    p.add_argument("--documents", type=int, default=224)
    p.add_argument("--readers", type=int, default=4)
    p.add_argument("--interval", type=float, default=0.65)
    p.add_argument("--update-interval", type=float, default=9.0)
    p.add_argument("--reconnect", type=int, default=100)
    opts = p.parse_args()
    if opts.until and opts.until.tzinfo is None:
        p.error("Specify the timezone of the cutoff")
    if (
        not 2 <= opts.readers <= 12
        or opts.documents < 8
        or min(opts.interval, opts.update_interval) <= 0
        or opts.reconnect < 1
    ):
        p.error("Use positive intervals, two or more readers and at least eight documents")
    run(opts)
