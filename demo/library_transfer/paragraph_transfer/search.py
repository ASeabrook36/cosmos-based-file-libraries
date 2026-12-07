"""Seal and replay same-scope full-text ranks and citable source selections for every reader."""

import argparse
import gzip
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.numbered_prose.search import neighbor_order
from demo.library_transfer.paper_tree import nodes, pack
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import reader, select
from .fetch import HERE, OUT

CAPS = (160, 450, 900)
ARMS = (
    "flat85",
    "flat190",
    "near190",
    "flat425",
    "near425",
    "paragraph",
    "shifted",
    "uniform",
    "bundle",
    "bundleShifted",
)


def freeze():
    select.main()
    files = [
        HERE / f for f in ("protocol.md", "select.py", "fetch.py", "reader.py", "search.py", "score.py", "labels.py")
    ]
    files += [Path(m.__file__).resolve() for m in (nodes, pack)]
    files += [
        OUT / "neutral-lock.json",
        study.TRIAL / "reader" / "engine.py",
        study.TRIAL / "numbered_prose" / "search.py",
    ]
    study.write_once(
        OUT / "search-design.json",
        dict(
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files}, arms=list(ARMS), caps=list(CAPS)
        ),
    )


def runfile(f, encoder):
    doc = f["document"]
    path = OUT / "corpus" / doc
    assert study.filehash(path) == f["sha256"]
    src = nodes.Source(path.read_bytes().decode())
    units = reader.build(src, f["units"])
    indexes = {}
    cost = {}
    for arm, spans in units.items():
        t = perf_counter()
        ix = Hybrid([src.text[n.lo : n.hi] for n in spans], encoder)
        indexes[arm] = ix
        cost[arm] = dict(
            units=len(spans),
            indexedOriginalTokens=sum(tokens(src.text[n.lo : n.hi]) for n in spans),
            vectorBytes=ix.vectors.nbytes,
            lexicalBytes=len(ix.db.serialize()),
            buildMs=round(1000 * (perf_counter() - t), 3),
        )
    out = []
    try:
        for seq, q in enumerate(f["questions"]):
            text = q["question"]
            t = perf_counter()
            v = encoder.encode([text], cache=False)[0]
            ems = 1000 * (perf_counter() - t)
            order = {}
            times = {}
            sc = {}
            for k, ix in indexes.items():
                t = perf_counter()
                sc[k] = ix.scores(text, v)
                order[k] = np.argsort(-sc[k], kind="stable").tolist()
                times[k] = 1000 * (perf_counter() - t)
            for a, b in (("near190", "flat190"), ("near425", "flat425")):
                order[a] = neighbor_order(order[b], sc[b])
            helpers = [units["flat85"][i] for i in order["flat85"]]
            row = dict(id=q["id"], embeddingMs=round(ems, 3), views={})
            ordering = ARMS[seq % len(ARMS) :] + ARMS[: seq % len(ARMS)]
            for cap in CAPS:
                for arm in ordering:
                    key = arm.replace("near", "flat") if arm.startswith("near") else arm
                    t = perf_counter()
                    p = pack.direct(src, doc, cap, units[key], order[arm], helpers, False)
                    ms = 1000 * (perf_counter() - t) + ems + sum(times[k] for k in {"flat85", key})
                    view = "\n\n".join(p.parts)
                    assert tokens(view) == p.used <= cap
                    row["views"][arm + "/" + str(cap)] = dict(
                        ranges=p.spans, tokens=p.used, sha256=study.qc.digest(view.encode()), ms=round(ms, 3)
                    )
            out.append(row)
    finally:
        for ix in indexes.values():
            ix.db.close()
    return dict(
        source=f["sha256"],
        units=len(units["paragraph"]),
        sourceTokens=tokens(src.text),
        characters=len(src.text),
        reachable=len(units["paragraph"]) > 1,
        displacedBoundaryOverlap=reader.boundary_overlap(units["paragraph"], units["shifted"]),
        bundleBoundaryOverlap=reader.boundary_overlap(units["bundle"], units["bundleShifted"]),
        cost=cost,
        rows=out,
    )


def run(panel, family):
    freeze()
    data = study.read(OUT / "neutral.json")
    folder = OUT / panel / family
    folder.mkdir(parents=True, exist_ok=True)
    docs = [f for f in data if f["panel"] == panel and f["family"] == family]
    with DenseEncoder("/private/tmp/fli-paragraph-transfer-" + family + ".sqlite") as enc:
        for n, f in enumerate(docs, 1):
            dest = folder / (f["document"] + ".json.gz")
            if not dest.exists():
                a = runfile(f, enc)
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(
                    gzip.compress(json.dumps(a, separators=(",", ":"), ensure_ascii=False).encode(), mtime=0)
                )
                tmp.replace(dest)
            if n % 4 == 0:
                print(panel, family, n, "of", len(docs), flush=True)
    study.write_once(
        folder / "sources-lock.json",
        dict(
            design=study.filehash(OUT / "search-design.json"),
            files={p.name: study.filehash(p) for p in sorted(folder.glob("*.json.gz"))},
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    cli.add_argument("family", choices=("qmsum", "qasper", "squad"))
    a = cli.parse_args()
    run(a.panel, a.family)
