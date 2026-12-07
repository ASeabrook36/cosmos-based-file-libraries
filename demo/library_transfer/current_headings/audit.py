"""Verify exact rank and rendering invariance when indexed texts are identical."""

import gzip
import json
from collections import Counter

from demo.library_transfer.current_baseline.physical import load, paths
from demo.library_transfer.current_baseline.sizes import REGISTRY
from demo.library_transfer.eval import study

from .build import ARMS, OUT, forms


def run():
    results = []
    for label in REGISTRY:
        location, _, _ = paths(label, 425)
        queries = study.read(location / "queries.json")
        records = json.loads(gzip.decompress((OUT / label / "packets.json.gz").read_bytes()))
        scopes = {}
        for key in sorted({q["scope"] for q in queries.values()}):
            idx = load(location / key)
            stored = [txt for (txt,) in idx.hybrid.db.execute("SELECT body FROM item ORDER BY rowid")]
            texts, _ = forms(idx.chunks, stored)
            scopes[key] = {a: sum(x != y for x, y in zip(stored, lines, strict=True)) for a, lines in texts.items()}
            idx.hybrid.db.close()
        for arm in ARMS:
            stats = Counter()
            stats["differentIndexedRows"] = sum(s[arm] for s in scopes.values())
            for qid, q in queries.items():
                original = records[qid]["actual"]
                alt = records[qid][arm]
                same_index = not scopes[q["scope"]][arm]
                same_rank = original["rankingSHA"] == alt["rankingSHA"]
                same_projection = original["packet"] == alt["packet"]
                assert not same_index or same_rank
                assert not same_rank or same_projection
                stats["questions"] += 1
                stats["scopeIndexCompletelyIdentical"] += int(same_index)
                stats["sameFullRanking"] += int(same_rank)
                stats["sameOriginalProjection"] += int(same_projection)
            results.append(dict(panel=REGISTRY[label][0], arm=arm, **stats))
    study.write_once(OUT / "ranking-invariance.json", results)
    print("Verified", len(results), "panel-arm invariance audits")


if __name__ == "__main__":
    run()
