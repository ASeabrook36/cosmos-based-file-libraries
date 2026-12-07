"""Measure lossless encodings of the durable reader's per-document artifact on consumed scale inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zlib
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from benchmark_projection import distribution, historical_sources, make_stress, timed

from fli_demo.context_projection_records import Prepared, packed
from fli_demo.section_links_mcp import MD_LINK, codes
from fli_demo.source_context import table_cells, words
from fli_demo.source_context_dates import interval


def coordinate_form(artifact):
    # Successive accepted rows in the same table need one range plus the identity-column number.
    groups = []
    for (node, header, col), entries in groupby(
        artifact["authority"], lambda r: (r["node"], r["header"], r["identityColumn"])
    ):
        for _, seq in groupby(enumerate(r["line"] for r in entries), lambda p: p[1] - p[0]):
            lines = [n for _, n in seq]
            groups.append([node, header, col, lines[0], lines[-1]])
    return {**artifact, "authority": groups}


def rebuild(raw, canonical):
    artifact = json.loads(raw)
    lines = canonical.decode("utf-8").splitlines(keepends=True)
    titles = {node: title for node, _, title, _, _ in artifact["nodes"]}
    restored = []
    for node, header, col, lo, hi in artifact["authority"]:
        headings = table_cells(lines[header - 1]) if header else ()
        for n in range(lo, hi + 1):
            cells = table_cells(lines[n - 1]) if header else ()
            label = cells[col] if header else titles[node]
            subject = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", label)
            restored.append(
                {
                    "node": node,
                    "line": n,
                    "header": header,
                    "identityColumn": col,
                    "subject": list(words(subject)),
                    "codes": sorted({c.casefold() for c in codes(label)}),
                    "links": sorted({m[1] for m in MD_LINK.finditer(lines[n - 1])}),
                    "subjectLinks": [m[1] for m in MD_LINK.finditer(label)] if header else [],
                    "bounds": list(interval(headings, cells)) if header else [None, None],
                }
            )
    return {**artifact, "authority": restored}


def measure(docs):
    sizes = defaultdict(int)
    latency = defaultdict(list)
    counts = {"sourceDocuments": len(docs), "authorityRows": 0}
    parity = hashlib.sha256()
    for name, canonical in sorted(docs.items()):
        built = Prepared.build(canonical, name, name)
        expanded = {**built.artifact, "authority": built.authority}
        raw = packed(expanded).encode()
        sparse = packed(coordinate_form(expanded)).encode()
        zipped = zlib.compress(raw, 6)
        zipped_sparse = zlib.compress(sparse, 6)
        sizes["originals"] += len(canonical)
        sizes["coordinateJson"] += len(sparse)
        sizes["readerJson"] += len(raw)
        sizes["compressedReaderJson"] += len(zipped)
        sizes["compressedCoordinateJson"] += len(zipped_sparse)
        counts["authorityRows"] += len(built.authority)
        operations = {
            "parseReaderJson": (json.loads, (raw,)),
            "inflateAndParseReaderJson": (lambda blob: json.loads(zlib.decompress(blob)), (zipped,)),
            "rebuildReaderFromSourceAndCoordinateJson": (rebuild, (sparse, canonical)),
            "rebuildReaderFromSourceAndCompressedCoordinates": (
                lambda blob, src: rebuild(zlib.decompress(blob), src),
                (zipped_sparse, canonical),
            ),
        }
        for op, (fn, args) in operations.items():
            elapsed, obj = timed(lambda fn=fn, args=args: fn(*args))
            assert packed(obj).encode() == raw
            latency[op].append(elapsed)
        parity.update(hashlib.sha256(raw).digest())
    return {
        "counts": counts,
        "payloadBytes": dict(sizes),
        "warmPerDocumentCPU": {k: distribution(v) for k, v in latency.items()},
        "orderedRestoredArtifactDigest": parity.hexdigest(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    docs, _, _ = historical_sources()
    results = {}
    for size in (len(docs), 128, 512):
        for n in range(len(docs), size):
            docs[f"fabricated-{n}.md"] = make_stress(n)
        results[size] = measure(docs)
    result = {
        "method": "Offline encoding comparison of the exact frozen per-document reader artifact. Coordinate-only "
        "encoding stores consecutive accepted authority row positions, node, header and identity column. Rebuild "
        "resolves original bytes and deterministically derives the same printed subjects, codes, links and dates. "
        "Each restored artifact matches exact UTF-8 JSON serialization, including ordering. The SQL posting indexes "
        "and canonical originals remain separate, and are excluded from these payload byte totals. Per-document "
        "elapsed CPU path uses canonical bytes already in memory, excluding I/O, transport and source-SHA checks. "
        "The existing durable reader continues to use expanded JSON. This experiment does not estimate Cosmos RU.",
        "compression": "zlib DEFLATE level 6 per document",
        "azureRequests": 0,
        "modelCalls": 0,
        "results": results,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
