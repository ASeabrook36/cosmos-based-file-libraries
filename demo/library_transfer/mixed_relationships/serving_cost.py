"""Measure the price of an optional structured index against ordinary passage search in a genuinely mixed library."""

import argparse
import random
from collections import defaultdict
from statistics import mean, median
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare
from demo.library_transfer.linked_tables.serving import Search
from demo.library_transfer.linked_tables.shared_cost import size
from demo.library_transfer.linked_tables.shared_vectors import SharedSearch
from demo.library_transfer.reader import DenseEncoder

from . import search


def run(panel):
    base = search.ROOT / panel
    index = study.read(base / "whole-library/index.json")
    sealed = study.read(base / "whole-library/complete.json")
    public = study.read(base / "questions.json")
    # The general reader also accepts the durable archive of original Git blobs in a clean replay.
    with patch.object(prepare, "CACHE", search.ROOT / "blobs"):
        lib = search.library(base)
    with DenseEncoder(prepare.DATA / f"mixed-relationship-index-{panel}.sqlite") as enc:
        ix = SharedSearch(lib, enc)
        ordinary = Search(lib, enc, representations=("flat",))
        try:
            shared = size(ix)
            work = []
            for q in public:
                qid = q["id"]
                f = base / "whole-library" / (prepare.sha(qid)[:20] + ".json.gz")
                assert study.filehash(f) == sealed["questions"][qid]
                old = outcomes.load(f)["views"]
                vec = enc.encode([q["question"]], cache=False)[0]
                for arm in search.METHODS:
                    for cap in (900, 1900):
                        got, t = ix.retrieve(q["question"], arm, cap, vector=vec)
                        ref = old[f"{arm}/{cap}"]
                        assert all(ref[field] == v for field, v in got.items()) and ref["route"] == t["route"]
                    if arm in ("guarded", "flat", "nearby"):
                        work.append((q, arm, old[f"{arm}/900"]["sha256"]))
            samples = defaultdict(list)
            for rep in range(3):
                random.Random((138 if panel == "A" else 1138) + rep).shuffle(work)
                for q, arm, digest in work:
                    engine = ix if arm == "guarded" else ordinary
                    packet, s = engine.retrieve(q["question"], arm)
                    assert packet["sha256"] == digest
                    samples[arm].append(dict(id=q["id"], rep=rep, ms=s["totalMs"]))
        finally:
            ix.close()
            ordinary.close()
    raw = index["representations"]
    flat_bytes = raw["flat"]["vectorBytes"] + raw["flat"]["lexicalBytes"]
    cold_seconds = raw["parts"]["seconds"]
    mean_delta = mean(x["ms"] for x in samples["guarded"]) - mean(x["ms"] for x in samples["flat"])
    report = dict(
        inputs=study.filehash(base / "whole-library/complete.json"),
        questions=len(public),
        sourceViewsVerified=len(public) * 10,
        passageOnlyBytes=flat_bytes,
        sharedDualIndexBytes=shared["totalBytes"],
        originalUTF8Bytes=index["sourcesBytes"],
        sharedByteDelta=shared["totalBytes"] - flat_bytes,
        representation=shared,
        additionalColdIndexSeconds=cold_seconds,
        generativeModelCallsAtIngestion=0,
        localIngestEncoder="MiniLM ONNX; structural text with the same index representation shares its saved vector",
        queryMs={
            k: dict(
                mean=mean(vv["ms"] for vv in vs),
                median=median(vv["ms"] for vv in vs),
                p95=float(np.quantile([vv["ms"] for vv in vs], 0.95)),
            )
            for k, vs in samples.items()
        },
        marginalLocalMsPerQuestion=[
            dict(
                queriesPerLibraryRevision=n,
                amortizedExtraBuildMs=1000 * cold_seconds / n,
                extraElapsedWithMeanQueryMs=1000 * cold_seconds / n + mean_delta,
            )
            for n in (10, 100, 1000, 10000)
        ],
        accounting="Amortized cold structural build uses the measured original ingestion with cache shared between "
        "indexes. Comparable local elapsed times on a shared host. Index size excludes raw sources, "
        "Python object overhead, cache, and infrastructure. Model generation is measured independently.",
        samples=samples,
    )
    dest = base / "whole-library" / "shared-serving.json"
    if dest.exists():
        v = study.read(dest)
        assert v["inputs"] == report["inputs"] and v["sharedByteDelta"] == report["sharedByteDelta"]
    else:
        study.qc.save(dest, report)
    print(panel, report["sourceViewsVerified"], flat_bytes, shared["totalBytes"], report["queryMs"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
