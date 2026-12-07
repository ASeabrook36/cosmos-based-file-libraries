"""Verified local MiniLM inference, with an optional content-keyed vector cache."""

import base64
import hashlib
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

import numpy as np

MODEL = "Xenova/all-MiniLM-L6-v2@751bff37182d3f1213fa05d7196b954e230abad9"
SHA = {
    "model.onnx": "759c3cd2b7fe7e93933ad23c4c9181b7396442a2ed746ec7c1d46192c469c46e",
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
}


class DenseEncoder:
    def __init__(self, cache_path=None):
        loc = Path(os.environ.get("library_ENCODER_DIR", "/private/tmp/fli-threeway-repaired-dec03/encoder"))
        py = os.environ.get("library_ENCODER_PYTHON", str(loc / "venv/bin/python"))
        for name, expected in SHA.items():
            with (loc / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError(f"Incorrect local encoder file {name}")
        self.pipe = subprocess.Popen(
            [py, str(Path(__file__).with_name("encoder_worker.py")), str(loc)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.cache = sqlite3.connect(str(cache_path or ":memory:"), timeout=60)
        self.cache.execute("CREATE TABLE IF NOT EXISTS vectors (digest BLOB PRIMARY KEY, embedding BLOB NOT NULL)")
        self.elapsed = 0.0
        self.inferred = 0
        self.warm_hits = 0
        self.key = (
            MODEL + hashlib.sha256(Path(__file__).with_name("encoder_worker.py").read_bytes()).hexdigest()
        ).encode()

    def encode(self, texts, *, cache=True):
        ordering = [hashlib.sha256(self.key + t.encode()).digest() for t in texts]
        if not ordering:
            return np.empty((0, 384), dtype=np.float32)
        unique = dict(zip(ordering, texts, strict=True))
        saved = {}
        if cache:
            keys = list(unique)
            for p in range(0, len(keys), 400):
                group = keys[p : p + 400]
                sql = "SELECT digest, embedding FROM vectors WHERE digest IN (" + ",".join("?" * len(group)) + ")"
                saved.update(self.cache.execute(sql, group).fetchall())
        self.warm_hits += len(saved)
        ahead = [key for key in unique if key not in saved]
        if ahead:
            t = time.perf_counter()
            self.pipe.stdin.write(json.dumps([unique[key] for key in ahead]) + "\n")
            self.pipe.stdin.flush()
            line = self.pipe.stdout.readline()
            if not line:
                raise RuntimeError("Local MiniLM worker exited")
            buf = base64.b64decode(line)
            vectors = np.frombuffer(buf, dtype="<f4").reshape(len(ahead), 384)
            if not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5):
                raise ValueError("Incorrect normalized embeddings")
            new = [(k, v.tobytes()) for k, v in zip(ahead, vectors, strict=True)]
            if cache:
                with self.cache:
                    self.cache.executemany("INSERT OR IGNORE INTO vectors VALUES (?,?)", new)
            saved.update(new)
            self.elapsed += time.perf_counter() - t
            self.inferred += len(ahead)
        return np.frombuffer(b"".join(saved[k] for k in ordering), dtype="<f4").reshape(len(ordering), 384)

    def close(self):
        self.pipe.stdin.close()
        self.pipe.wait(timeout=10)
        self.pipe.stdout.close()
        self.cache.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
