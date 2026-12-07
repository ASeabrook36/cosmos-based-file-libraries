"""Evaluate contextual passage vectors with identical BM25, locations and evidence ceilings."""

import argparse
import base64
import hashlib
import json
import sqlite3
import subprocess
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import terms
from demo.library_transfer.scoped.reader import Resolver

HERE = Path(__file__).resolve().parent


class Embeddings:
    def __init__(self, model, python, cache):
        self.pipe = subprocess.Popen(
            [python, HERE / "worker.py", model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        self.db = sqlite3.connect(cache)
        self.db.execute("CREATE TABLE IF NOT EXISTS responses(hash BLOB PRIMARY KEY, value TEXT)")
        self.salt = (HERE / "worker.py").read_bytes() + (model / "receipt.json").read_bytes()

    def fetch(self, args):
        req = json.dumps(args, ensure_ascii=False)
        key = hashlib.sha256(self.salt + req.encode()).digest()
        row = self.db.execute("SELECT value FROM responses WHERE hash=?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        self.pipe.stdin.write(req + "\n")
        self.pipe.stdin.flush()
        raw = self.pipe.stdout.readline()
        if not raw:
            raise RuntimeError("Local token encoder stopped")
        result = json.loads(raw)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO responses VALUES(?,?)", (key, raw))
        return result

    def close(self):
        self.pipe.stdin.close()
        self.pipe.wait(timeout=12)
        self.pipe.stdout.close()
        self.db.close()


def rankscore(scores):
    rank = np.argsort(-scores, kind="stable")
    x = np.empty(len(rank))
    x[rank] = 1 / (12 + np.arange(len(rank)))
    return x


class PoolIndex:
    def __init__(self, e, emb):
        self.e, self.emb = e, emb
        self.stats = {}
        blocks = defaultdict(list)
        for i, u in enumerate(e.flat):
            blocks[u.doc].append(i)
        self.vectors = {
            k: np.zeros((len(e.flat), 512), dtype=np.float32) for k in ("standard", "isolated", "document", "section")
        }
        self.sources = {None: list(range(len(e.flat))), **blocks}
        self.lex = {}
        for doc, indices in blocks.items():
            ids = e.by_doc[doc]
            pos = {k: j for j, k in enumerate(ids)}
            req = dict(
                title=e.label(doc),
                texts=[e.atoms[k].text for k in ids],
                sections=[e.atoms[k].section for k in ids],
                windows=[[pos[k] for k in e.flat[i].keys] for i in indices],
            )
            r = emb.fetch(req)
            for mode, v in self.vectors.items():
                rows = np.frombuffer(base64.b64decode(r["vectors"][mode]), dtype="<f4").reshape(r["shape"])
                assert np.allclose(np.linalg.norm(rows, axis=1), 1, atol=1e-5)
                v[indices] = rows
            self.stats[doc] = {k: r[k] for k in ("seconds", "encoderCalls", "encoderTokens", "shape")}
        for doc, rows in self.sources.items():
            db = sqlite3.connect(":memory:")
            db.execute("CREATE VIRTUAL TABLE body USING fts5(text, tokenize='porter unicode61')")
            db.executemany(
                "INSERT INTO body(rowid,text) VALUES(?,?)",
                ((j + 1, e.label(e.flat[i].doc) + "\n" + e.flat[i].text) for j, i in enumerate(rows)),
            )
            self.lex[doc] = db

    def packet(self, query, doc):
        started = time.perf_counter()
        q = np.frombuffer(base64.b64decode(self.emb.fetch({"query": query})["query"]), dtype="<f4")
        embed = time.perf_counter() - started
        expr = " OR ".join('"' + w + '"' for w in terms(query)[:64])
        rows = self.sources[doc]
        lex = np.zeros(len(rows))
        if expr:
            for j, (i,) in enumerate(
                self.lex[doc].execute("SELECT rowid FROM body WHERE body MATCH ? ORDER BY bm25(body),rowid", (expr,))
            ):
                lex[i - 1] = 1 / (12 + j)
        views = {}
        for mode, v in self.vectors.items():
            start = time.perf_counter()
            dense = rankscore(v[rows] @ q)
            for scoretype, score in (("Hybrid", 0.7 * lex + 0.3 * dense), ("Dense", dense)):
                rank = [rows[i] for i in np.argsort(-score, kind="stable")]
                for shape in ("Flat", "Near") if scoretype == "Hybrid" else ("Flat",):
                    groups = []
                    for i in rank:
                        u = self.e.flat[i]
                        keys = list(u.keys)
                        if shape == "Near":
                            sib = self.e.by_doc[u.doc]
                            keys = list(range(max(sib[0], keys[0] - 2), min(sib[-1], keys[-1] + 2) + 1))
                        groups.append(keys)
                    p = self.e._pack(groups, 900)
                    p["queryEmbeddingMsIncludingCache"] = round(embed * 1000, 3)
                    p["diagnosticElapsedMs"] = round((time.perf_counter() - start) * 1000, 3)
                    views[mode + scoretype + shape] = p
        return views

    def close(self):
        for db in self.lex.values():
            db.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("fixture", "queries", "model", "python", "cache", "minilm-cache", "out", "stats"):
        cli.add_argument("--" + k, type=Path, required=True)
    a = cli.parse_args()
    emb = Embeddings(a.model, a.python, a.cache)
    try:
        with DenseEncoder(a.minilm_cache) as en:
            e = Engine(a.fixture / "corpus", en)
            try:
                idx = PoolIndex(e, emb)
                titles = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
                resolver = Resolver(e.titles, titles)
                out = []
                for q in json.loads(a.queries.read_bytes()):
                    assert set(q) == {"id", "question"}
                    scope = resolver.resolve(q["question"])
                    out.append({**q, "arms": idx.packet(scope.query, scope.document)})
                a.out.write_text(json.dumps(out, indent=2) + "\n")
                a.stats.write_text(json.dumps(idx.stats, indent=2) + "\n")
                idx.close()
            finally:
                e.close()
    finally:
        emb.close()


if __name__ == "__main__":
    main()
