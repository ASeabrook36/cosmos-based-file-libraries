"""Replay the same persisted production search at several fixed reader budgets."""

import hashlib
import json
from collections import Counter
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder

from .format_coverage import adjusted
from .physical import load, paths
from .sizes import OUT, REGISTRY
from .trial import HERE

CAPS = [450, 650, 900, 1200, 1800]


def run(panel):
    root = OUT / panel
    if (root / "budget-sensitivity.json").exists():
        return
    ev = ProofCoverage(REGISTRY[panel][0])
    rel = adjusted(ev)
    old = {z["id"]: z["arms"] for z in study.read(root / "packets.json")}
    rows = []
    # Queries use the same encoder and persisted physical collection. Reproduce the seed packet at 900 exactly.
    with DenseEncoder() as encoder:
        for target in (425, 500):
            location, manifest, _ = paths(panel, target)
            design = study.read(manifest)
            for file in design["files"]:
                assert study.filehash(location / file["name"]) == file["sha256"]
            queries = study.read(location / "queries.json")
            indexes = {}
            for qid, q in queries.items():
                if q["scope"] not in indexes:
                    indexes[q["scope"]] = load(location / q["scope"])
                vec = encoder.encode([q["query"]])[0]
                for cap in CAPS:
                    v = indexes[q["scope"]].packet(q["query"], vec, True, cap)
                    if cap == 900:
                        assert v == old[qid]["v" + str(target) + "Nearby"]
                    digest = hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    rows.append(
                        dict(
                            id=qid,
                            target=target,
                            cap=cap,
                            strict=ev.score(qid, v),
                            formatTolerant=rel.score(qid, v),
                            tokens=v["tokens"],
                            returnedSHA256=digest,
                        )
                    )
            for idx in indexes.values():
                idx.hybrid.db.close()
    agg = []
    for cap in CAPS:
        pair = {t: {r["id"]: r for r in rows if r["cap"] == cap and r["target"] == t} for t in (425, 500)}
        b = pair[500]
        a = pair[425]
        delta = Counter(
            int(z["formatTolerant"]) - int(b[q]["formatTolerant"])
            for q, z in a.items()
            if z["formatTolerant"] is not None
        )
        agg.append(
            dict(
                cap=cap,
                all=len(a),
                keyed=sum(delta.values()),
                wins=delta[1],
                losses=delta[-1],
                complete425=sum(z["formatTolerant"] is True for z in a.values()),
                complete500=sum(z["formatTolerant"] is True for z in b.values()),
                mean425Tokens=round(mean(z["tokens"] for z in a.values()), 2),
                mean500Tokens=round(mean(z["tokens"] for z in b.values()), 2),
            )
        )
    study.write_once(
        root / "budget-sensitivity.json",
        dict(panel=panel, protocolSHA256=study.filehash(HERE / "budget-protocol.md"), rows=rows, summary=agg),
    )
    print(panel, agg, flush=True)


if __name__ == "__main__":
    for tag in REGISTRY:
        run(tag)
