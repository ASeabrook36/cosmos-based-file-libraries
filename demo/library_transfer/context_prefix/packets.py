"""Use context phrases exclusively as search input and return only original source ranges."""

import argparse
import hashlib
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid
from demo.library_transfer.scoped.reader import ScopedLibrary


class ContextIndex:
    def __init__(self, engine, records):
        self.engine = engine
        self.pointers = []
        positions = defaultdict(int)
        by_key = {(s.doc, s.line, s.a, s.b): i for i, s in enumerate(engine.atoms)}
        texts = []
        for u in engine.flat:
            row = records[u.doc, positions[u.doc]]
            positions[u.doc] += 1
            if (
                row["revision"] != engine.digests[u.doc]
                or row["passageSHA256"] != hashlib.sha256(u.text.encode()).hexdigest()
            ):
                raise ValueError("Stale contextual passage")
            pointers = []
            for p in row["pointers"]:
                k = by_key[p["document"], p["start_line"], p["start_char"], p["end_char"]]
                if p != engine._source(k):
                    raise ValueError("Changed original context target")
                pointers.append(k)
            self.pointers.append(pointers)
            texts.append("\n".join(filter(None, [engine.label(u.doc), row["prefix"], u.text])))
        self.index = Hybrid(texts, engine.encoder)

    def packets(self, query):
        e = self.engine
        standard = {arm: e.packet(query, arm) for arm in ("flat", "nearby")}
        start = time.perf_counter()
        vec = e.encoder.encode([query], cache=False)[0]
        embed = time.perf_counter()
        rank = np.argsort(-self.index.scores(query, vec), kind="stable")
        groups = defaultdict(list)
        for i in rank:
            u = e.flat[i]
            keys = list(u.keys)
            doc = e.by_doc[u.doc]
            near = list(range(max(doc[0], keys[0] - 2), min(doc[-1], keys[-1] + 2) + 1))
            groups["ctxFlat"].append(keys)
            groups["ctxNearby"].append(near)
            groups["ctxOriginal"].extend([keys, self.pointers[i]])
        rank_ms = (time.perf_counter() - start) * 1000
        for arm, g in groups.items():
            begin = time.perf_counter()
            packet = e._pack(g, 900)
            standard[arm] = {
                **packet,
                "retrievalMs": rank_ms + 1000 * (time.perf_counter() - begin),
                "queryEmbeddingMs": 1000 * (embed - start),
            }
        return standard


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "questions", "cache", "ingest", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    a = c.parse_args()
    records = {(r["document"], r["position"]): r for r in json.loads((a.ingest / "records.json").read_bytes())}
    meta = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder(a.cache) as encoder:
        lib = ScopedLibrary(a.fixture / "corpus", encoder, meta)
        readers = {}
        try:
            output = []
            for q in json.loads(a.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Neutral questions required")
                scope = lib.resolver.resolve(q["question"])
                if scope.document not in readers:
                    readers[scope.document] = ContextIndex(lib.get_engine(scope.document), records)
                output.append({**q, "arms": readers[scope.document].packets(scope.query)})
            a.out.write_text(json.dumps(output, indent=2) + "\n")
        finally:
            for r in readers.values():
                r.index.db.close()
            lib.close()


if __name__ == "__main__":
    main()
