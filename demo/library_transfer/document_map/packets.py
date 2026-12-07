"""Search an ingestion-time document map, opening only original, revision-checked source fragments."""

import argparse
import itertools
import json
import time
from pathlib import Path

import numpy as np

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid
from demo.library_transfer.scoped.reader import ScopedLibrary


class SourceMap:
    def __init__(self, engine, entries):
        self.engine = engine
        address = {(a.doc, a.line, a.a, a.b): k for k, a in enumerate(engine.atoms)}
        self.support = []
        descriptions = []
        self.entry_docs = []
        for r in entries:
            doc = r["document"]
            if doc not in engine.digests:
                continue
            if engine.digests[doc] != r["sha256"]:
                raise ValueError("Stale source map")
            keys = []
            for span in r["spans"]:
                k = address[doc, span["line"], span["start"], span["end"]]
                if engine.atoms[k].text != span["text"]:
                    raise ValueError("Source fragment changed")
                keys.append(k)
            descriptors = engine.label(doc) + "\n" + r["query"] + "\n" + r["claim"]
            descriptions.append(descriptors)
            self.support.append(keys)
            self.entry_docs.append(doc)
        self.descriptions = Hybrid(descriptions, engine.encoder) if descriptions else None
        self.in_passages = {}
        for i, window in enumerate(engine.flat):
            for k in window.keys:
                self.in_passages.setdefault(k, []).append(i)
        self.whole = engine._pack([engine.by_doc[engine.docs[0]]], 900) if len(engine.docs) == 1 else None
        if self.whole and len(self.whole["sources"]) != len(engine.by_doc[engine.docs[0]]):
            self.whole = None

    def packet(self, question, policy, cap=900):
        e = self.engine
        start = time.perf_counter()
        v = e.encoder.encode([question], cache=False)[0]
        embedded = time.perf_counter()
        raw, order = e._direct(question, v)
        if self.whole and self.whole["tokens"] <= cap:
            result = self.whole
        else:
            ranking = self.descriptions.scores(question, v) if self.descriptions else np.array([])
            paired = []
            for idx, ks in enumerate(self.support):
                hits = [max(raw[i] for i in self.in_passages[k]) for k in ks]
                score = 0.75 * ranking[idx] + 0.25 * max(hits)
                paired.append((score, idx))
            linked = []
            for _score, idx in sorted(paired, key=lambda t: -t[0]):
                keys = self.support[idx]
                headers = [e.dependencies[k] for k in keys if k in e.dependencies]
                linked.append(list(dict.fromkeys(headers + keys)))
            flat = [list(e.flat[i].keys) for i in order]
            if policy == "map":
                groups = linked + flat
            elif policy == "mixed":
                groups = flat[:1] + list(itertools.chain.from_iterable(zip(linked, flat[1:], strict=False))) + flat[1:]
            elif policy == "lead":
                groups = linked[:1] + list(itertools.chain.from_iterable(zip(flat, linked[1:], strict=False))) + flat
            else:
                raise ValueError(policy)
            result = e._pack(groups, cap)
        return {
            **result,
            "retrievalMs": (time.perf_counter() - start) * 1000,
            "queryEmbeddingMs": (embedded - start) * 1000,
        }

    def close(self):
        if self.descriptions:
            self.descriptions.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "questions", "ingest", "out"):
        parser.add_argument("--" + n, type=Path, required=True)
    parser.add_argument("--policies", nargs="+", default=["map", "mixed", "lead"])
    parser.add_argument("--budgets", nargs="+", type=int, default=[720, 900])
    a = parser.parse_args()
    records = json.loads((a.ingest / "records.json").read_bytes())
    provenance = json.loads((a.fixture / "provenance.json").read_bytes())
    titles = provenance.get("files", {})
    with DenseEncoder() as enc:
        library = ScopedLibrary(a.fixture / "corpus", enc, titles)
        maps = {}
        try:
            rows = []
            for q in json.loads(a.questions.read_bytes()):
                assert set(q) == {"id", "question"}
                scope = library.resolver.resolve(q["question"])
                if scope.document not in maps:
                    maps[scope.document] = SourceMap(library.get_engine(scope.document), records)
                m = maps[scope.document]
                arms = {
                    f"{policy}{budget}": m.packet(scope.query, policy, budget)
                    for policy in a.policies
                    for budget in a.budgets
                }
                rows.append({**q, "arms": arms})
            a.out.write_text(json.dumps(rows, indent=2) + "\n")
        finally:
            for m in maps.values():
                m.close()
            library.close()


if __name__ == "__main__":
    main()
