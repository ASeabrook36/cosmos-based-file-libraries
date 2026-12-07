"""Measure real serialized local FTS indexes, float32 vectors and lossless source-range metadata."""

import hashlib
import json
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.reader import dense

from .nodes import Source
from .trial import DIRECT, OUT, PAPERS, TREES, build


class CachedRows:
    def __init__(self):
        self.db = sqlite3.connect(f"file:{CACHE}?mode=ro", uri=True)
        worker = Path(dense.__file__).with_name("encoder_worker.py")
        self.prefix = (dense.MODEL + hashlib.sha256(worker.read_bytes()).hexdigest()).encode()

    def encode(self, texts):
        keys = [hashlib.sha256(self.prefix + v.encode()).digest() for v in texts]
        values = {}
        for p in range(0, len(keys), 400):
            group = keys[p : p + 400]
            cmd = "SELECT digest,embedding FROM vectors WHERE digest IN (" + ",".join("?" for _ in group) + ")"
            values.update(self.db.execute(cmd, group).fetchall())
        assert all(k in values for k in keys), "A frozen vector is absent from the local cache"
        vs = np.frombuffer(b"".join(values[k] for k in keys), dtype="<f4").reshape(len(keys), 384)
        assert np.allclose(np.linalg.norm(vs, axis=1), 1, atol=1e-5)
        return vs


def range_bytes(ns, paths=False):
    refs = []
    for n in ns:
        item = [n.lo, n.hi, n.depth]
        if paths:
            item.append(n.path)
        refs.append(item)
    return len(json.dumps(refs, ensure_ascii=False, separators=(",", ":")).encode())


def main():
    rs = json.loads((OUT / "scores.json").read_text())
    source_rows = json.loads((PAPERS / "selection.json").read_text())["questions"]
    assert len(rs) == len(source_rows) == 85
    cache = CachedRows()
    totals = defaultdict(Counter)
    trees = Counter()
    source_bytes = 0
    started = time.perf_counter()
    for row in source_rows:
        f = PAPERS / "corpus" / (row["paper"] + ".md")
        source_bytes += f.stat().st_size
        src = Source(f.read_text().removesuffix("\n"))
        units, idx, sets, _, _ = build(src, cache)
        for k, h in idx.items():
            h.db.commit()
            totals[k].update(
                dict(
                    lexicalSQLiteBytes=len(h.db.serialize()),
                    vectorBytes=h.vectors.nbytes,
                    rangeBytes=range_bytes(units[k], k in ("tleaf", "tsection", "alllevels")),
                    rows=len(units[k]),
                )
            )
            h.db.close()
        for arm, ns in sets.items():
            trees[arm] += range_bytes(ns, arm.startswith("author"))
    cache.db.close()
    perarm = {}
    for arm in [*DIRECT, *TREES]:
        needed = (
            ({DIRECT[arm]} if arm.startswith("whole") else {"leaf", DIRECT[arm]})
            if arm in DIRECT
            else ({"tleaf"} if arm == "authorTitledLeafTree" else {"leaf"})
        )
        record = Counter()
        for k in needed:
            record.update(totals[k])
        record["treeRangesBytes"] = trees.get(arm, 0)
        record["indexBytes"] = sum(v for k, v in record.items() if k.endswith("Bytes"))
        perarm[arm] = dict(record)
    out = dict(
        physicalIndexByUnit=totals,
        arms=perarm,
        sharedOriginalSourceBytes=source_bytes,
        verifiedCacheOnly=True,
        files=len(rs),
        treeRangesBytes=trees,
    )
    from demo.library_transfer.paper_overviews.freeze import save

    save(OUT / "storage.json", out)
    md = [
        "# Physical local index cost",
        f"This reconstruction measures each local file-scoped SQLite FTS5 database after commit, the actual 384-float "
        f"vectors and compact JSON containing every source range. The 85 original source files occupy {source_bytes:,} "
        "bytes shared by all arms. The table counts each required index once per reader. The position hierarchy "
        "stores original parent ranges and genuine path labels. A global index would have different "
        "per-file overhead and storage behavior.",
        table(
            [
                "Reader",
                "Searchable vector rows",
                "FTS bytes",
                "Vector bytes",
                "Indexed range bytes",
                "Extra parent bytes",
                "Total index bytes",
            ],
            [
                [
                    k,
                    r["rows"],
                    r["lexicalSQLiteBytes"],
                    r["vectorBytes"],
                    r["rangeBytes"],
                    r["treeRangesBytes"],
                    r["indexBytes"],
                ]
                for k, r in perarm.items()
            ],
        ),
        "Anchored direct readers store the direct index plus the common 190-token locator. A strict whole-node reader "
        "only needs its direct index. The tree readers search their small leaves and use a compact range map for "
        "parent lookup. Shared originals, executable code and the CPU model are excluded from the totals. "
        "Every vector was reconstructed from its content-hashed original cache entry. No inference ran in this check.",
    ]
    (OUT / "storage.md").write_text("\n\n".join(md) + "\n")
    print("Measured all 85 file-scoped index sets in", round(time.perf_counter() - started, 1), "seconds")


if __name__ == "__main__":
    main()
