"""Check de-duplicated embedding storage against independently indexed retrieval and frozen source spans."""

import argparse
import random
from collections import defaultdict
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

from . import outcomes, prepare, serving_cost
from .reader import Library
from .serving import Search
from .shared_vectors import SharedSearch


def size(ix):
    vectors = sum(r["vectorBytes"] for r in ix.build.values())
    lexical = sum(r.get("lexicalBytes", 0) for r in ix.build.values())
    edges = ix.links["linked"].nbytes
    return dict(
        vectorAndMapBytes=vectors,
        lexicalBytes=lexical,
        edgeBytes=edges,
        totalBytes=vectors + lexical + edges,
        parts=ix.build,
    )


def run(panel):
    src = prepare.OUT / panel
    selection = study.read(prepare.OUT / "selection.json")["groups"][panel]
    baseline = study.read(src / "serving-cost.json")
    expected = {
        r["id"]: outcomes.load(src / (prepare.sha(r["id"])[:20] + ".json.gz"))["ranges"]["library"] for r in selection
    }
    lib = Library(selection)
    methods = serving_cost.METHODS
    timings = defaultdict(list)
    checks = 0
    with DenseEncoder(prepare.DATA / f"hybridqa-{panel}.sqlite") as encoder:
        separate = Search(lib, encoder)
        shared = SharedSearch(lib, encoder)
        try:
            sizes = {"separate": size(separate), "shared": size(shared)}
            for r in selection:
                q, key = r["question"], r["id"]
                vector = encoder.encode([q], cache=False)[0]
                for cap in (900, 1900):
                    for arm in methods:
                        v, d = separate.retrieve(q, arm, cap, vector=vector)
                        w, e = shared.retrieve(q, arm, cap, vector=vector)
                        assert v == w and d["route"] == e["route"], (panel, key, arm, cap)
                        if arm != "guarded":
                            assert v == expected[key][f"{arm}/{cap}"]
                        elif cap == 900:
                            assert v == baseline["guarded"][key]["packet"]
                        checks += 1
            samples = [
                (r, method, name)
                for r in selection
                for method in ("flat", "linked", "guarded")
                for name in ("shared", "separate")
            ]
            for repeat in range(3):
                random.Random(725526 + repeat).shuffle(samples)
                for row, method, name in samples:
                    ix = shared if name == "shared" else separate
                    packet, times = ix.retrieve(row["question"], method)
                    key = row["id"]
                    target = (
                        baseline["guarded"][key]["packet"] if method == "guarded" else expected[key][f"{method}/900"]
                    )
                    assert packet == target
                    timings[name + "/" + method].append(dict(id=key, rep=repeat, **times))
        finally:
            separate.close()
            shared.close()
    summaries = {
        name: dict(
            n=len(v),
            medianMs=median(z["totalMs"] for z in v),
            p95Ms=float(np.quantile([z["totalMs"] for z in v], 0.95)),
        )
        for name, v in timings.items()
    }
    dst = src / "shared-serving-cost.json"
    result = dict(
        frozenSources=study.filehash(src / "serving-cost.json"),
        evidenceComparisons=checks,
        storage=sizes,
        timing=summaries,
        samples=timings,
        accounting="Embedding matrix, index row maps, lexical index bytes and original link offsets. "
        "Excludes shared original documents, Python objects, deployment replicas and cache. "
        "Latencies randomize implementation and reader on a shared host, including fresh query encoding.",
    )
    if dst.exists():
        old = study.read(dst)
        assert old["evidenceComparisons"] == checks and all(
            old["storage"][k]["totalBytes"] == v["totalBytes"] for k, v in sizes.items()
        )
    else:
        study.qc.save(dst, result)
    print(
        panel,
        checks,
        {k: v["totalBytes"] for k, v in sizes.items()},
        {k: round(v["medianMs"], 2) for k, v in summaries.items()},
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
