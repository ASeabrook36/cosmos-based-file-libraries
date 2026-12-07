"""Summarize measured disk use and paired local retrieval timing without estimating Azure price."""

import json
from collections import defaultdict
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from .physical import PANELS, paths
from .sizes import OUT


def run():
    summary = []
    times = []
    pending = []
    for panel in PANELS:
        for target in (500, 425):
            _, storage, runtime = paths(panel, target)
            if not storage.is_file() or not runtime.is_file():
                pending.append([panel, target, storage.is_file(), runtime.is_file()])
                continue
            d = study.read(storage)
            acc = defaultdict(int)
            all_bytes = 0
            allocated = 0
            for f in d["files"]:
                acc[f["name"].split("/")[-1]] += f["bytes"]
                all_bytes += f["bytes"]
                allocated += f["allocatedBytes"]
            summary.append(
                dict(
                    panel=panel,
                    target=target,
                    files=d["scopeCount"],
                    chunks=d["nativeChunkCount"],
                    uniqueVectorInferences=d["distinctVectorInferences"],
                    sourceBytes=d["originalSourceBytes"],
                    ftsBytes=acc["lexical.sqlite"],
                    vectorBytes=acc["vectors.npy"],
                    projectionBytes=acc["projection.jsonl"],
                    artifactBytes=all_bytes,
                    allocatedFilesystemBytes=allocated,
                    parseMs=d["parsedAndMappedMs"],
                    encodeAndPersistMs=d["buildAndPersistMs"],
                )
            )
            t = study.read(runtime)
            cold = t["freshProcess"]
            warm = t["warm"]
            times.append(
                dict(
                    panel=panel,
                    target=target,
                    warmQueries=len(warm),
                    freshProcesses=len(cold),
                    coldQueryMs=round(median(z["totalMs"] for z in cold), 2),
                    coldPythonProcessMs=round(median(z["freshPythonProcessWallMs"] for z in cold), 2),
                    warmQueryMs=round(median(z["totalMs"] for z in warm), 2),
                    warmP95Ms=round(float(np.percentile([z["totalMs"] for z in warm], 95)), 2),
                    warmRetrievalPackMs=round(median(z["rankAndPackMs"] for z in warm), 2),
                    warmQueryEncodingMs=round(median(z["queryEmbeddingMs"] for z in warm), 2),
                )
            )
    data = dict(storage=summary, timing=times, pending=pending)
    (OUT / "physical-latest.json").write_text(json.dumps(data, indent=2) + "\n")
    headings = [
        "Panel",
        "Target",
        "Chunks",
        "FTS bytes",
        "Vector bytes",
        "Serving text/map bytes",
        "Total bytes",
        "Allocated bytes",
    ]
    h = [
        "Panel",
        "Target",
        "Cold query ms",
        "Cold process ms",
        "Warm query ms",
        "Warm p95 ms",
        "Warm rank/pack ms",
        "Warm query embedding ms",
    ]
    txt = [
        "# Measured local storage and retrieval time",
        (
            "The on-disk artifacts are actual SQLite FTS5 databases, normalized float32 local embedding "
            "arrays and JSON-lines source text with character offsets. The source text and offsets are "
            "included in the total. The original file bytes and any Azure index or service costs are "
            "separate."
        ),
        table(
            headings,
            [
                [
                    r[k]
                    for k in (
                        "panel",
                        "target",
                        "chunks",
                        "ftsBytes",
                        "vectorBytes",
                        "projectionBytes",
                        "artifactBytes",
                        "allocatedFilesystemBytes",
                    )
                ]
                for r in summary
            ],
        ),
        "## Timings",
        (
            "Three fresh interpreter and encoder processes each fetched one preselected question per setting "
            "and library. The complete fresh-process number includes Python startup, loading benchmark inputs "
            "and verifying the outputs. Cold query time begins before loading that query’s persisted index. "
            "Warm times cover real uncached query embeddings, ranking and 900-token packing for two complete "
            "additional passes. Every returned original source receipt and packet was identical to the frozen "
            "study. Shared host load and OS filesystem caches are uncontrolled."
        ),
        table(
            h,
            [
                [
                    r[k]
                    for k in (
                        "panel",
                        "target",
                        "coldQueryMs",
                        "coldPythonProcessMs",
                        "warmQueryMs",
                        "warmP95Ms",
                        "warmRetrievalPackMs",
                        "warmQueryEncodingMs",
                    )
                ]
                for r in times
            ],
        ),
    ]
    if pending:
        txt.extend(["## Pending", table(["Panel", "Target", "Storage ready", "Timings ready"], pending)])
    (OUT / "physical-readout.md").write_text("\n\n".join(txt) + "\n")


if __name__ == "__main__":
    run()
