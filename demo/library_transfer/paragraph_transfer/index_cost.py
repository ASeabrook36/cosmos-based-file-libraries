"""Measure an empty and a populated embedding cache on the same prospectively selected originals."""

import hashlib
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from . import reader
from .fetch import OUT, h

COST = OUT / "independent-index-cost"
ARMS = ("paragraph", "shifted", "bundle", "flat85", "flat190", "flat425")


def freeze():
    docs = study.read(OUT / "neutral.json")
    selected = []
    for family in ("squad", "qasper", "qmsum"):
        for panel in "AB":
            cohort = [d for d in docs if d["family"] == family and d["panel"] == panel]
            selected.append(min(cohort, key=lambda d: h("index-cost/" + d["document"])))
    COST.mkdir(exist_ok=True)
    initial = study.filehash(Path(__file__))
    if (COST / "replay-amendment.json").exists():
        amendment = study.read(COST / "replay-amendment.json")
        assert amendment["replay"] == initial
        initial = study.filehash(COST / "sealed-method.py")
        assert amendment["initial"] == initial
    study.write_once(
        COST / "plan.json",
        dict(
            source=study.filehash(OUT / "neutral-lock.json"),
            code=initial,
            documents=[s["document"] for s in selected],
            arms=list(ARMS),
            measurement="One stable-hash choice per family and panel, no answer outcomes. Warm process "
            "and model weights. Clear a temporary in-memory embedding cache for each file and arm, then "
            "repeat with its populated cache. Include the common 85-token locator. Check indexed vector "
            "and SQLite bytes are identical. No Azure, network calls or hosted inference.",
        ),
    )
    return selected


def build(src, units, arm, enc):
    start = perf_counter()
    inferred, hits = enc.inferred, enc.warm_hits
    identity = hashlib.sha256()
    vectors = vector_bytes = lexical_bytes = 0
    for name in dict.fromkeys(("flat85", arm)):
        chunks = [src.text[n.lo : n.hi] for n in units[name]]
        index = Hybrid(chunks, enc)
        try:
            lexical = index.db.serialize()
            vector = index.vectors.tobytes()
            identity.update(vector)
            identity.update(lexical)
            lexical_bytes += len(lexical)
            vector_bytes += len(vector)
            vectors += len(chunks)
        finally:
            index.db.close()
    return dict(
        seconds=round(perf_counter() - start, 5),
        inferences=enc.inferred - inferred,
        cacheHits=enc.warm_hits - hits,
        sha256=identity.hexdigest(),
        vectors=vectors,
        vectorBytes=vector_bytes,
        lexicalBytes=lexical_bytes,
    )


def main():
    docs = freeze()
    with DenseEncoder() as enc:
        # Load weights and warm the actual inference worker independently of all measured indices.
        enc.encode(["Index timing warmup."], cache=False)
        for doc in docs:
            dest = COST / (doc["document"] + ".json")
            if dest.exists():
                continue
            orig = OUT / "corpus" / doc["document"]
            assert study.filehash(orig) == doc["sha256"]
            src = Source(orig.read_bytes().decode())
            units = reader.build(src, doc["units"])
            measurements = {}
            for arm in sorted(ARMS, key=lambda a: h(doc["document"] + "/order/" + a)):
                with enc.cache:
                    enc.cache.execute("DELETE FROM vectors")
                cold = build(src, units, arm, enc)
                warm = build(src, units, arm, enc)
                assert cold["sha256"] == warm["sha256"] and cold["inferences"] > 0 and warm["inferences"] == 0
                measurements[arm] = {"cold": cold, "warm": warm}
            study.write_once(dest, measurements)
            print(doc["family"], doc["panel"], "measured", flush=True)
    rows = []
    for fam in ("squad", "qasper", "qmsum"):
        files = [study.read(COST / (d["document"] + ".json")) for d in docs if d["family"] == fam]
        for arm in ARMS:
            rows.append(
                [
                    fam,
                    arm,
                    sum(f[arm]["cold"]["vectors"] for f in files),
                    round(sum(f[arm]["cold"]["seconds"] for f in files), 3),
                    round(sum(f[arm]["warm"]["seconds"] for f in files), 3),
                    sum(f[arm]["cold"]["inferences"] for f in files),
                ]
            )
    md = [
        "# Local new-index and cache-replay time",
        "Each corpus contributes two independently selected files. Each index starts with an empty "
        "local embedding cache and is rebuilt from an immediately populated cache. The 85-token crop "
        "locator is included in every arm. Operating-system and model weights were warm. File parsing "
        "and preparing candidate boundaries are shared and excluded. Times include index construction, "
        "its checksummed serialization, and concurrent workstation load.",
        table(
            [
                "Family",
                "Index",
                "Vectors",
                "Cold seconds for two files",
                "Warm seconds for two files",
                "Unique strings embedded cold",
            ],
            rows,
        ),
        "The two nearby strategies reuse their corresponding passage index. The separately measured "
        "88-file index-size and service operations report covers the full sample.",
    ]
    (COST / "readout.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    main()
