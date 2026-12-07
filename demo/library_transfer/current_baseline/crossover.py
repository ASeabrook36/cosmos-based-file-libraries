"""Lock and replay exactly the same original chunk ranking across five common budgets."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder

from .crop import Crops
from .engine import pack
from .format_coverage import adjusted
from .physical import build, load, paths
from .sizes import OUT, REGISTRY
from .trial import HERE

CAPS = [450, 650, 900, 1250, 1800]
TARGETS = [190, 425, 500]
ROOT = OUT / "crossover"
CACHE = Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")


def lock():
    ROOT.mkdir(exist_ok=True)
    deps = [
        HERE / n
        for n in ("crossover.py", "crop.py", "crossover-protocol.md", "physical.py", "engine.py", "format_coverage.py")
    ]
    deps += [OUT / "budget-lock.json", OUT / "lock.json", *[OUT / p / "packets.json" for p in REGISTRY]]
    study.write_once(
        ROOT / "lock.json",
        dict(
            caps=CAPS,
            targets=TARGETS,
            nearHalf=[190, 425, 425, 500, 500],
            twoFit=[190, 190, 425, 500, 500],
            dependencies={str(p.relative_to(study.ROOT)): study.filehash(p) for p in deps},
            earlierPlanExecuted=False,
        ),
    )


def orders(tag):
    out = ROOT / tag
    out.mkdir(exist_ok=True)
    if (out / "orders.json.gz").exists():
        return
    payload = {}
    with DenseEncoder(CACHE) as encoder:
        for target in TARGETS:
            location, manifest, _ = paths(tag, target)
            for f in study.read(manifest)["files"]:
                assert study.filehash(location / f["name"]) == f["sha256"]
            queries = study.read(location / "queries.json")
            indexes = {}
            by_q = {}
            for qid, q in queries.items():
                scope = q["scope"]
                if scope not in indexes:
                    indexes[scope] = load(location / scope)
                idx = indexes[scope]
                vec = encoder.encode([q["query"]])[0]
                scores = idx.hybrid.scores(q["query"], vec)
                flat = [int(i) for i in np.argsort(-scores, kind="stable")]
                neighbor = []
                for i in flat:
                    neighbor.append(i)
                    adj = [
                        j
                        for j in (i - 1, i + 1)
                        if 0 <= j < len(scores) and idx.chunks[i].document == idx.chunks[j].document
                    ]
                    if adj:
                        neighbor.append(max(adj, key=lambda j: scores[j]))
                by_q[qid] = dict(scope=scope, query=q["query"], rank=flat, neighbor=list(dict.fromkeys(neighbor)))
            for idx in indexes.values():
                idx.hybrid.db.close()
            payload[str(target)] = by_q
    (out / "orders.json.gz").write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))


def evaluate(tag):
    path = ROOT / tag
    if (path / "receipts.json.gz").exists():
        return
    ranked = json.loads(gzip.decompress((path / "orders.json.gz").read_bytes()))
    old = {r["id"]: r["arms"] for r in study.read(OUT / tag / "packets.json")}
    panel = REGISTRY[tag][0]
    ev = ProofCoverage(panel)
    corrected = adjusted(ev)
    originals = {d: (h, ls) for d, (ls, h) in ev.documents.items()}
    results = []
    for target in TARGETS:
        location, _, _ = paths(tag, target)
        indexes = {}
        for qid, q in ranked[str(target)].items():
            scope = q["scope"]
            if scope not in indexes:
                indexes[scope] = load(location / scope)
            native = indexes[scope].chunks
            options = [(f"v{target}", native, q["rank"]), (f"v{target}Nearby", native, q["neighbor"])]
            if target == 500:
                options.extend(
                    [
                        (mode + "425Serve", Crops(native, q["query"], mode), q["neighbor"])
                        for mode in ["leading", "centered"]
                    ]
                )
            for arm, representation, order in options:
                for cap in CAPS:
                    v = pack(representation, order, cap)
                    if cap == 900 and arm in old[qid]:
                        assert v == old[qid][arm], (tag, qid, arm)
                    # Includes the raw character-coordinate and revision validator even on an unscorable source key.
                    study.check_sources(v, originals, cap)
                    strict = ev.score(qid, v)
                    yes = corrected.score(qid, v)
                    assert not strict or yes
                    digest = hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    results.append(
                        dict(
                            id=qid,
                            arm=arm,
                            cap=cap,
                            strict=strict,
                            complete=yes,
                            tokens=v["tokens"],
                            packetSHA256=digest,
                        )
                    )
        for idx in indexes.values():
            idx.hybrid.db.close()
    (path / "receipts.json.gz").write_bytes(gzip.compress(json.dumps(results, separators=(",", ":")).encode(), mtime=0))
    study.write_once(
        path / "receipt-lock.json",
        dict(
            source=study.filehash(ROOT / "lock.json"),
            orders=study.filehash(path / "orders.json.gz"),
            receipts=study.filehash(path / "receipts.json.gz"),
            rows=len(results),
        ),
    )
    print("Verified", tag, len(results), "different returned openings", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["lock", "materialize190", "rank", "score"])
    parser.add_argument("panels", nargs="*")
    args = parser.parse_args()
    if args.phase == "lock":
        lock()
    else:
        for n, h in study.read(ROOT / "lock.json")["dependencies"].items():
            assert study.filehash(study.ROOT / n) == h
        for tag in args.panels or REGISTRY:
            if args.phase == "materialize190":
                build(tag, 190, CACHE)
            elif args.phase == "rank":
                orders(tag)
            else:
                evaluate(tag)
