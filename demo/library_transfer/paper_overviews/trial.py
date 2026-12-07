"""Query-scoped hybrid controls and a metadata-only section-index ablation. No grader input."""

import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval.study import check_sources
from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.scoped.reader import DocumentEngine
from .select import OUT
from .freeze import HERE, sha, save

ARMS = ("flat", "nearby", "raw425_neighbor", "structure", "diverseFlat", "indexedSections", "abstractThenFlat")
CACHE = Path("/private/tmp/library-public-bench/overview-vectors.sqlite")


def custom(e, query, arm):
    start = time.perf_counter()
    vector = e.encoder.encode([query], cache=False)[0]
    embedded = time.perf_counter()
    _, rank = e._direct(query, vector)
    if arm == "abstractThenFlat":
        abstract = [k for k, a in enumerate(e.atoms) if not a.head and a.path and a.path[-1].casefold() == "abstract"]
        groups = [abstract[:4], *[e.flat[j].keys for j in rank]]
    else:
        buckets = defaultdict(list)
        for j in rank:
            unit = e.flat[j]
            votes = Counter(e.atoms[k].section for k in unit.keys if not e.atoms[k].head)
            owner = votes.most_common(1)[0][0] if votes else unit.section
            buckets[owner].append(unit.keys)
        order = list(buckets)
        if arm == "indexedSections":
            scores = e.sec_index.scores(query, vector)
            order = sorted(order, key=lambda n: -scores[e.sec_pos[(e.flat[0].doc, n)]])
        groups = [buckets[n][i] for i in range(max(map(len, buckets.values()))) for n in order if i < len(buckets[n])]
    view = e._pack(groups, 900)
    return dict(**view, retrievalMs=1000 * (time.perf_counter() - start), queryEmbeddingMs=1000 * (embedded - start))


def main():
    lock = json.loads((OUT / "freeze.json").read_text())
    for s in ("select.py", "freeze.py", "trial.py", "score.py", "protocol.md"):
        assert sha(HERE / s) == lock[s]
    assert sha(OUT / "selection.json") == lock["selection"]
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    timings = []
    with DenseEncoder(CACHE) as encoder:
        for no, row in enumerate(rows):
            doc = row["paper"] + ".md"
            target = OUT / "receipts" / (row["id"] + ".json")
            src = OUT / "corpus" / doc
            assert sha(src) == lock["corpus/" + doc]
            if target.exists():
                continue
            started = time.perf_counter()
            e = DocumentEngine(OUT / "corpus", encoder, doc)
            raw = RawReader(e)
            ingested = time.perf_counter() - started
            originals = {doc: (sha(src), src.read_text().splitlines())}
            views = {}
            for arm in ARMS[no % len(ARMS) :] + ARMS[: no % len(ARMS)]:
                q = row["question"]
                if arm in ("flat", "nearby", "structure"):
                    view = e.packet(q, arm)
                elif arm == "raw425_neighbor":
                    view = raw.packet(q, arm)
                else:
                    view = custom(e, q, arm)
                check_sources(view, originals, 900)
                views[arm] = view
            save(target, dict(id=row["id"], paper=row["paper"], views=views, indexSeconds=ingested))
            raw.close()
            e.close()
            timings.append(ingested)
            if (no + 1) % 5 == 0 or no == len(rows) - 1:
                print(f"{no + 1}/{len(rows)} verified papers; {len(views)} arms", flush=True)


if __name__ == "__main__":
    main()
