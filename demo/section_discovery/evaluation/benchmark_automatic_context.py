"""Local byte/coordinate audit and warm latency comparison on historical, previously consumed libraries."""

import argparse
import hashlib
import random
import re
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

import tiktoken
from quota_cli import load, save
from run_pilot import BASE

from fli_demo.section_mcp import encoded
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES
from fli_demo.source_context_mcp import ContextLibrary

ENCODING = tiktoken.get_encoding("cl100k_base")
SCOPES = {"manual": BASE, "short": BASE / "hard", **{n: BASE / "hard" / n for n in ("reserve", "transfer", "long")}}
ARMS = ("passages", "local_context", "context")


def positions(rows):
    return {(r["document"], n) for r in rows for n in range(r["start_line"], r["end_line"] + 1)}


def independence(files):
    """Resolve ATX ancestry and leading-pipe table labels in original bytes, independently of product indexes."""
    wanted = {}
    for name, content in files.items():
        ancestry, table, fenced = [], None, None
        original = content.decode().splitlines()
        for n, text in enumerate(original, 1):
            trimmed = text.strip()
            fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", text)
            if fence and not fenced:
                fenced = fence[1]
                table = None
            elif fenced:
                if fence and fence[1][0] == fenced[0] and len(fence[1]) >= len(fenced) and not fence[2].strip():
                    fenced = None
            else:
                marker = re.match(r"^ {0,3}(#{1,6})[ \t]+", text)
                if marker:
                    depth = len(marker[1])
                    ancestry = [(level, num) for level, num in ancestry if level < depth] + [(depth, n)]
                if not trimmed.startswith("|"):
                    table = None
                elif n < len(original) and re.match(r"^\s*\|\s*:?-{3,}", original[n]):
                    table = n
            needed = {index for _, index in ancestry}
            if table is not None and n > table + 1:
                needed.add(table)
            wanted[name, n] = {(name, num) for num in needed}
    return wanted


def verify(originals, hashes, data, baseline, rows, required):
    assert data["kind"] == baseline["kind"] and data["sources"][: len(baseline["sources"])] == baseline["sources"]
    extra = data["sources"][len(baseline["sources"]) :]
    primary_lines, additional_lines = positions(baseline["sources"]), positions(extra)
    assert primary_lines.isdisjoint(additional_lines)
    assert len(additional_lines) == sum(r["end_line"] - r["start_line"] + 1 for r in extra)
    assert len(extra) <= MAX_EXTRA_RANGES
    assert sum(len(r["text"].encode()) for r in extra) <= MAX_EXTRA_TEXT_BYTES
    assert len(encoded(data).encode()) - len(encoded(baseline).encode()) <= MAX_EXTRA_BYTES
    for r in data["sources"]:
        name, low, high = r["document"], r["start_line"], r["end_line"]
        assert 0 < low <= high <= len(originals[name])
        assert r["source_sha256"] == hashes[name]
        assert r["citation"] == f"{name}:L{low}-L{high}"
        assert r["text"] == "".join(originals[name][low - 1 : high])
    structural = set().union(*(required[k] for k in primary_lines))
    added = structural - primary_lines
    rows_with_headers = len(added & additional_lines)
    return Counter(
        {
            "questions": 1,
            "initialPassages": len(baseline["sources"]),
            "additionalCitations": len(extra),
            "totalMissingStructuralLinesAtOpening": len(added),
            "originalStructuralLinesRestored": rows_with_headers,
            "additionalTextBytes": sum(len(r["text"].encode()) for r in extra),
            "openingPayloadTokens": len(ENCODING.encode(encoded(data), disallowed_special=())),
            "listedPositiveFactsDelivered": sum(
                bool(c["evidence"])
                and not c.get("abstention")
                and all(
                    {(e["file"], n) for n in range(e["start"], e["end"] + 1)} <= primary_lines | additional_lines
                    for e in c["evidence"]
                )
                for c in rows
            ),
            "listedPositiveFacts": sum(bool(c["evidence"]) and not c.get("abstention") for c in rows),
        }
    )


def perf(samples):
    ordered = sorted(samples)
    return {
        "count": len(ordered),
        "medianMs": round(statistics.median(ordered), 3),
        "p95Ms": round(ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)], 3),
        "maximumMs": round(ordered[-1], 3),
    }


def measure(folder, items, *, rounds, boundary_checks):
    libs, build = {}, {}
    for arm in ARMS:
        t = time.perf_counter_ns()
        libs[arm] = ContextLibrary(folder, arm)
        build[arm] = (time.perf_counter_ns() - t) / 1e6
    counters = {a: Counter() for a in ARMS}
    equality = 0
    files = {p.name: p.read_bytes() for p in folder.glob("*.md")}
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if boundary_checks:
        original = {k: v.decode().splitlines(keepends=True) for k, v in files.items()}
        required = independence(files)
    for q, facts in items:
        base = libs["passages"].search(q)
        for arm in ARMS:
            d = libs[arm].search(q)
            assert d["sources"][: len(base["sources"])] == base["sources"]
            if boundary_checks:
                counters[arm].update(verify(original, hashes, d, base, facts, required))
        equality += 1
    rng = random.Random(382312)
    schedule = [(a, q) for a in ARMS for q, _ in items] * rounds
    rng.shuffle(schedule)
    timing = {a: [] for a in ARMS}
    for arm, q in schedule:
        start = time.perf_counter_ns()
        libs[arm].search(q)
        timing[arm].append((time.perf_counter_ns() - start) / 1e6)
    result = {
        "documents": len(files),
        "passages": len(libs["context"].passage_rows),
        "potentialAuthorityRows": len(libs["context"].context.rules),
        "queriesWithExactBaseParity": equality,
        "indexBuildMs": {k: round(v, 3) for k, v in build.items()},
        "retrievalMs": {a: perf(v) for a, v in timing.items()},
        "evidenceAudit": {a: dict(v) for a, v in counters.items()} if boundary_checks else None,
    }
    for lib in libs.values():
        lib.db.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scale", type=int, nargs="*", default=[128, 512])
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    result = {}
    combined = []
    with tempfile.TemporaryDirectory() as workspace:
        folder = Path(workspace)
        for label, root in SCOPES.items():
            items = [(q["question"], q["claims"]) for q in load(root / "evaluation/gold.json")]
            result[label] = measure(root / "corpus", items, rounds=args.rounds, boundary_checks=True)
            combined.extend(items)
            for f in (root / "corpus").glob("*.md"):
                assert not (folder / f.name).exists()
                (folder / f.name).write_bytes(f.read_bytes())
        result["combined"] = measure(folder, combined, rounds=args.rounds, boundary_checks=True)
        original = len(list(folder.glob("*.md")))
        for size in args.scale:
            for n in range(len(list(folder.glob("*.md"))), size):
                (folder / f"fabricated-{n}.md").write_text(
                    f"# Exchange register at Workshop {n}\n\n## Operating papers\n\n"
                    "The desk records each parcel, booking, admission or renewal under its original instrument.\n\n"
                    "| Instrument | Status | Effective from | Applies through |\n| --- | --- | --- | --- |\n"
                    + "".join(
                        f"| Binder H{n}-{j} | Issued | 2026-01-{j:02d} | 2026-02-{j:02d} |\n" for j in range(1, 10)
                    )
                    + "\n## Intake rule\n\nThe guest carrier records the due date of the paper on the original slip.\n"
                )
            result[f"scale-{size}"] = measure(folder, combined, rounds=args.rounds, boundary_checks=False)
        assert original == result["combined"]["documents"]
    save(
        args.output,
        {
            "method": "Previously consumed source libraries. Warm, mixed-order local in-process search times exclude "
            "MCP transport, serialization and model execution. Construct each local index once per condition. "
            "Higher document-count cases add synthetic registers with overlapping generic vocabulary and unique "
            "identifiers. Those cases measure latency and source-prefix parity. "
            "Counted opening tokens use cl100k_base.",
            "results": result,
            "modelCalls": 0,
            "azureSpendUSD": 0,
        },
    )


if __name__ == "__main__":
    main()
