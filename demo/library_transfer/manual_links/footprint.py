"""Measure the original-reference parser's incremental local representation."""

import gzip
import json
import time
from dataclasses import astuple
from statistics import median

from demo.library_transfer.eval import study as artifacts

from . import study


def run():
    seconds = []
    for _ in range(3):
        begin = time.perf_counter()
        manual = study.Manual(study.ROOT)
        docs = sorted(manual.lines)
        revs = [(d, artifacts.filehash(study.ROOT / d)) for d in docs]
        index = {d: i for i, d in enumerate(docs)}
        edges = []
        for source in docs:
            for edge in manual.edges[source]:
                values = list(astuple(edge))
                values[0], values[6] = index[edge.source], index[edge.target]
                edges.append(values)
        data = json.dumps({"fileRevisions": revs, "edges": edges}, separators=(",", ":")).encode()
        seconds.append(time.perf_counter() - begin)
    payload = gzip.compress(data, mtime=0)
    assert gzip.decompress(payload) == data
    design = artifacts.read(study.OUT / "design.json")
    assert dict(revs) == design["corpus"]["sourceFileSHA256"]
    out = study.OUT / "reference-index-cost.json"
    if out.is_file():
        old = artifacts.read(out)
        assert old["serializedBytes"] == len(data) and old["serializedSHA256"] == artifacts.qc.digest(data)
        return old
    result = {
        "designSHA256": artifacts.filehash(study.OUT / "design.json"),
        "scope": "Three local process-warm, filesystem-cache-warm timing passes. Parse the original "
        "files, headings, doc/ref roles and unique anchor targets, hash every source revision, and serialize "
        "the complete lookup table with integer file identifiers. The measured JSON/gzip sizes exclude "
        "the ordinary text and search indexes. These are local measurements.",
        "sourceFiles": len(docs),
        "edges": len(edges),
        "localSeconds": seconds,
        "medianSeconds": round(median(seconds), 3),
        "serializedBytes": len(data),
        "gzipBytes": len(payload),
        "serializedSHA256": artifacts.qc.digest(data),
        "languageModelCalls": 0,
    }
    artifacts.write_once(out, result)
    print(result, flush=True)
    return result


if __name__ == "__main__":
    run()
