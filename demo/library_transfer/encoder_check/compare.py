"""Compare the identical source-aware and conventional strategies under a second retrieval encoder."""

import argparse
import base64
import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import numpy as np

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.scoped.reader import ScopedLibrary


class Encoder:
    def __init__(self, cache):
        model = os.environ.get("library_BGE_DIR", "/private/tmp/library-public-bench/bge-model")
        py = os.environ.get(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        worker = Path(__file__).with_name("worker.py")
        self.p = subprocess.Popen([py, str(worker), model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.db = sqlite3.connect(cache)
        self.db.execute("CREATE TABLE IF NOT EXISTS bge (id BLOB PRIMARY KEY, v BLOB NOT NULL)")
        self.prefix = hashlib.sha256(worker.read_bytes() + (Path(model) / "receipt.json").read_bytes()).digest()

    def encode(self, texts, cache=True):
        if not texts:
            return np.empty((0, 768), dtype=np.float32)
        keys = [hashlib.sha256(self.prefix + (b"P" if cache else b"Q") + t.encode()).digest() for t in texts]
        unique = dict(zip(keys, texts, strict=True))
        answer = {}
        if cache:
            for start in range(0, len(unique), 400):
                ks = list(unique)[start : start + 400]
                answer.update(
                    self.db.execute("SELECT id,v from bge WHERE id IN (" + ",".join("?" * len(ks)) + ")", ks).fetchall()
                )
        missing = [k for k in unique if k not in answer]
        for start in range(0, len(missing), 480):
            subset = missing[start : start + 480]
            self.p.stdin.write(json.dumps({"query": not cache, "texts": [unique[k] for k in subset]}) + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("BGE encoder worker stopped")
            vals = np.frombuffer(base64.b64decode(line), dtype="<f4").reshape(len(subset), 768)
            if not np.allclose(np.linalg.norm(vals, axis=1), 1, atol=1e-5):
                raise ValueError("Invalid vectors")
            pairs = [(k, v.tobytes()) for k, v in zip(subset, vals, strict=True)]
            if cache:
                with self.db:
                    self.db.executemany("INSERT OR IGNORE INTO bge VALUES(?,?)", pairs)
            answer.update(pairs)
        return np.frombuffer(b"".join(answer[k] for k in keys), dtype="<f4").reshape(len(keys), 768)

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=15)
        self.p.stdout.close()
        self.db.close()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "questions", "cache", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--ingest", type=Path)
    a = c.parse_args()
    rows = []
    if a.ingest:
        validate(a.fixture / "corpus", a.ingest)
        rows = json.loads((a.ingest / "records.json").read_bytes())
    meta = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    enc = Encoder(a.cache)
    lib = ScopedLibrary(a.fixture / "corpus", enc, meta, rows)
    raw = {}
    try:
        out = []
        for q in json.loads(a.questions.read_bytes()):
            if set(q) != {"id", "question"}:
                raise ValueError("Neutral question required")
            scope = lib.resolver.resolve(q["question"])
            e = lib.get_engine(scope.document)
            if scope.document not in raw:
                raw[scope.document] = RawReader(e)
            views = {k: e.packet(scope.query, k) for k in ["flat", "nearby", "structure"]}
            views.update({k: raw[scope.document].packet(scope.query, k) for k in ["raw425_neighbor", "raw_multiscale"]})
            if rows:
                views["bundle900"] = lib.get_bundle(scope.document).retrieve(scope.query, "bundle", 900)
            out.append({**q, "arms": views})
        a.out.write_text(json.dumps(out, indent=2) + "\n")
    finally:
        for reader in raw.values():
            reader.close()
        lib.close()
        enc.close()


if __name__ == "__main__":
    main()
