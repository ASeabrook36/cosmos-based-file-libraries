"""Audit source parity and measure local durable indexed reads on historical and generated Markdown."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fli_demo import context_projection
from fli_demo.context_projection import Projection
from fli_demo.source_context import GENERIC, STATUS_WORDS
from fli_demo.source_context_mcp import ContextLibrary

BASE = Path(__file__).resolve().parents[2] / "section_discovery"
PAST = [BASE, BASE / "hard", *(BASE / "hard" / x for x in ("long", "reserve", "transfer"))]
AGENT = "reader"


def timed(call):
    start = time.perf_counter_ns()
    result = call()
    return (time.perf_counter_ns() - start) / 1e6, result


def distribution(samples):
    samples = sorted(samples)
    return {
        "n": len(samples),
        "p50Ms": round(statistics.median(samples), 3),
        "p95Ms": round(samples[(95 * len(samples) + 99) // 100 - 1], 3),
        "maxMs": round(samples[-1], 3),
    }


def summary_text(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def historical_sources():
    docs, qs, per_scope = {}, [], []
    for path in PAST:
        questions = [x["question"] for x in json.loads((path / "evaluation/gold.json").read_bytes())]
        scope = {f.name: f.read_bytes() for f in sorted((path / "corpus").glob("*.md"))}
        assert not ({*scope} & {*docs})
        per_scope.append((path, scope, questions))
        docs.update(scope)
        qs.extend(questions)
    return docs, qs, per_scope


def index(store, docs):
    return [store.publish(doc, doc, docs[doc]) for doc in sorted(docs)]


def audit(store, folder, questions, docs):
    frozen = ContextLibrary(folder)
    digest, handles, searches, extras = hashlib.sha256(), 0, 0, 0
    for q in questions:
        want = frozen.search(q)["sources"]
        got = store.search(q, AGENT)
        assert got["sources"] == want, q
        assert store.read_many(got["handles"], AGENT, library_revision=got["libraryRevision"]) == want
        if want:
            rebound = store.attach(q, got["handles"][: got["rankedCount"]], AGENT)
            assert rebound == got
        for h, row in zip(got["handles"], want, strict=True):
            original = docs[h["documentId"]]
            lines = original.decode().splitlines(keepends=True)
            assert "".join(lines[h["startLine"] - 1 : h["endLine"]]) == row["text"]
            assert hashlib.sha256(original).hexdigest() == h["sourceSHA256"]
        digest.update(summary_text(want).encode())
        handles += len(want)
        extras += len(want) - got["rankedCount"]
        searches += 1
    frozen.db.close()
    return {
        "identicalSearchAndAttachPackets": searches,
        "verifiedHandles": handles,
        "extraRanges": extras,
        "orderedEvidenceSHA256": digest.hexdigest(),
    }


def make_stress(n):
    return (
        f"# Exchange register at Workshop {n}\n\n## Operating papers\n\n"
        "The desk records each parcel, booking, admission or renewal under its original instrument.\n\n"
        "| Instrument | Status | Effective from | Applies through |\n| --- | --- | --- | --- |\n"
        + "".join(f"| Binder H{n}-{j} | Issued | 2026-01-{j:02d} | 2026-02-{j:02d} |\n" for j in range(1, 10))
        + "\n## Intake rule\n\nThe guest carrier records the due date of the paper on the original slip.\n"
    ).encode()


def storage(store):
    store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    row = store.db.execute(
        "SELECT sum(length(body)),sum(length(CAST(artifact AS BLOB))),count(*) FROM document WHERE status='ready'"
    ).fetchone()
    try:
        objects = {name: n for name, n in store.db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name")}
    except sqlite3.OperationalError:
        objects = None
    return {
        "originalBytes": row[0],
        "coordinateAndAuthorityJsonBytes": row[1],
        "documents": row[2],
        "completeDatabaseBytes": store.path.stat().st_size,
        "sqlitePageAllocationBytes": objects,
        "passageWindows": store.db.execute("SELECT count(*) FROM passage").fetchone()[0],
        "registryTermDocumentPairs": store.db.execute("SELECT count(*) FROM rule_term").fetchone()[0],
        "headingTermDocumentPairs": store.db.execute("SELECT count(*) FROM heading_term").fetchone()[0],
    }


def cold(root, q):
    open_ms, store = timed(lambda: Projection(root, "bench"))
    query_ms, packet = timed(lambda: store.search(q, AGENT))
    reread_ms, _ = timed(lambda: store.read_many(packet["handles"], AGENT))
    store.close()
    return {"openMs": open_ms, "searchMs": query_ms, "readReceiptMs": reread_ms}


def cold_processes(root, queries):
    durations = {k: [] for k in ("process", "open", "search", "readReceipt")}
    for q in queries:
        elapsed, result = timed(
            lambda q=q: subprocess.run(
                [sys.executable, __file__, "--probe", str(root), "--query", q],
                capture_output=True,
                check=True,
                text=True,
            )
        )
        durations["process"].append(elapsed)
        result = json.loads(result.stdout)
        for k in ("open", "search", "readReceipt"):
            durations[k].append(result[k + "Ms"])
    return {k: distribution(v) for k, v in durations.items()}


def measure(root, docs, qs, *, historical, fast):
    store = Projection.create(root / "storage", "bench")
    folder = root / "originals"
    folder.mkdir()
    for doc, content in docs.items():
        (folder / doc).write_bytes(content)
    build, _ = timed(lambda: index(store, docs))
    noop, checks = timed(lambda: index(store, docs))
    assert all(not v["changed"] for v in checks)
    parity = audit(store, folder, qs, docs)
    footprint = storage(store)
    rng = random.Random(9173)
    seq = list(qs)
    rng.shuffle(seq)
    representative = seq[: 3 if fast else 8]
    cold_stats = cold_processes(root / "storage", representative)
    warm = {k: [] for k in ("passageSearch", "searchWithContext", "attachAlreadyRanked", "readPacket")}
    candidates = []
    for q in seq:
        # Pair on the exact same packet and randomize the two search conditions.
        arms = [True, False]
        rng.shuffle(arms)
        for arm in arms:
            t, p = timed(lambda q=q, arm=arm: store.search(q, AGENT, govern=arm))
            warm["searchWithContext" if arm else "passageSearch"].append(t)
            if arm and p["sources"]:
                candidates.append(len(next(reversed(store._views))[1]))
                dur, rows = timed(
                    lambda p=p: store.read_many(p["handles"], AGENT, library_revision=p["libraryRevision"])
                )
                assert rows == p["sources"]
                warm["readPacket"].append(dur)
                applied, r = timed(lambda q=q, p=p: store.attach(q, p["handles"][: p["rankedCount"]], AGENT))
                assert r == p
                warm["attachAlreadyRanked"].append(applied)
    changed_doc = sorted(docs)[len(docs) // 2]
    before = {
        r[0]: (r[1], r[2], r[3]) for r in store.db.execute("SELECT id,generation,digest,artifactDigest FROM document")
    }
    elapsed = []
    for i in range(6 if fast else 20):
        ms, res = timed(
            lambda i=i: store.publish(
                changed_doc,
                changed_doc,
                docs[changed_doc] + f"\nFresh publication {i}.\n".encode(),
                expected_generation=1 + i,
            )
        )
        assert res["generation"] == i + 2 and res["changed"]
        elapsed.append(ms)
    after = {
        r[0]: (r[1], r[2], r[3]) for r in store.db.execute("SELECT id,generation,digest,artifactDigest FROM document")
    }
    assert [doc for doc in before if before[doc] != after[doc]] == [changed_doc]
    first_after_change, _ = timed(lambda: store.search(representative[0], AGENT))
    store.close()
    return {
        "documents": len(docs),
        "historicalQuestions": historical,
        "queries": len(qs),
        "freshDatabaseImportMs": round(build, 3),
        "noChangeResyncMs": round(noop, 3),
        "singleDocumentReplace": distribution(elapsed),
        "otherDocumentPublicationsUnchanged": len(docs) - 1,
        "firstSearchAfterReplacementMs": round(first_after_change, 3),
        "bytesAndCounts": footprint,
        "freshProcess": cold_stats,
        "warm": {k: distribution(v) for k, v in warm.items()},
        "candidateDocsPerSearch": {"p50": statistics.median(candidates), "max": max(candidates)},
        "sourceParity": parity,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--scale", nargs="+", default=[128, 512], type=int)
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--broad-postings", action="store_true", help="Reproduce the candidate fan-out control")
    parser.add_argument("--probe", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--query", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        print(json.dumps(cold(args.probe, args.query)))
        return
    if not args.output:
        parser.error("--output is required")
    if args.broad_postings:
        context_projection.lookup_terms = lambda row: set(row["subject"]) - GENERIC - STATUS_WORDS | set(row["codes"])
    docs, qs, scopes = historical_sources()
    original_count = len(docs)
    results = {"historicalScopes": {}, "scale": {}}
    with tempfile.TemporaryDirectory() as scratch:
        workspace = Path(scratch)
        for root, scope, questions in scopes:
            with tempfile.TemporaryDirectory(dir=workspace) as sub:
                store = Projection.create(Path(sub), "scope")
                index(store, scope)
                results["historicalScopes"][str(root.relative_to(BASE))] = audit(
                    store, root / "corpus", questions, scope
                )
                store.close()
        for size in (len(docs), *args.scale):
            if size < len(docs):
                raise ValueError("Scale sizes must increase")
            n_hist = len(qs)
            for n in range(len(docs), size):
                docs[f"fabricated-{n}.md"] = make_stress(n)
            requests = (
                qs
                if size == original_count
                else [
                    *qs,
                    *[
                        f"Which standing binder H{n}-3 applies at Workshop {n} after 2026-02-03?"
                        for n in range(size - 8, size)
                    ],
                ]
            )
            dest = workspace / f"n-{size}"
            dest.mkdir()
            results["scale"][str(size)] = measure(dest, docs, requests, historical=n_hist, fast=args.fast)
    receipt = {
        "indexStrategy": "all distinguishing tokens"
        if args.broad_postings
        else "one mandatory anchor per spelling + codes",
        "method": (
            "One library-local SQLite WAL database, FULL default durability, local SSD. "
            "Build and no-change measurements use immutable byte inputs in memory and "
            "include normalization, stored original, sparse projection, local FTS, per-document commits. "
            "Latencies measure Python calls without model, MCP or network. "
            "Cold probes start new Python processes with an OS page cache that may be warm. "
            "Warm trials reuse one connection, randomize questions and conditions, "
            "use the same source inputs and caps. "
            "Standalone scope comparisons use existing consumed questions. "
            "Stress libraries add generic, overlapping dates and printed IDs. "
            "Hash checks and frozen source packet parity cover all measured queries. "
            "Local allocation includes FTS duplicate text plus original bytes. "
            "No Azure requests, inference, hosted latency or cost extrapolation."
        ),
        "runtime": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "machine": platform.machine(),
            "os": platform.system(),
        },
        "modelCalls": 0,
        "azureRequests": 0,
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
