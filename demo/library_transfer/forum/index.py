"""Index each full BRIGHT library with content-only passage vectors and original parent pointers."""

import argparse
import hashlib
import re
import sqlite3
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

REVISION = "8c3fa985016abc6b0e914d82dd01950e0669c0b7"
DOMAINS = ("economics", "psychology", "earth_science", "sustainable_living")


def source(folder, config, domain):
    manifest = study.read(folder / "manifest.json")
    assert manifest["revision"] == REVISION
    name = f"{config}/{domain}-00000-of-00001.parquet"
    expected = next(h for path, h, _ in manifest["files"] if path == name)
    path = folder / name.replace("/", "-")
    assert study.filehash(path) == expected
    return pq.read_table(path), expected


def spans(text):
    start = 0
    while start < len(text):
        end = min(start + 790, len(text))
        if end < len(text):
            for sep in ("\n\n", "\n", ". ", " "):
                cut = text.rfind(sep, start + 495, end)
                if cut >= 0:
                    end = cut + len(sep)
                    break
        if text[start:end].strip():
            yield start, end
        if end == len(text):
            return
        new = max(start + 1, end - 125)
        match = re.search(r"\s", text[new:end])
        start = new + match.end() if match else end


def build(domain, data, target):
    out = target / domain
    out.mkdir(parents=True, exist_ok=True)
    done = out / "index.json"
    if done.exists():
        return
    rows, source_sha = source(data, "long_documents", domain)
    corpus = rows.to_pylist()
    started = time.perf_counter()
    db = sqlite3.connect(out / "passages.sqlite")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS files(pos INTEGER PRIMARY KEY, name TEXT UNIQUE, body TEXT, revision TEXT);
        CREATE TABLE IF NOT EXISTS pointers(pos INTEGER PRIMARY KEY, doc INTEGER, a INTEGER, b INTEGER);
        CREATE VIRTUAL TABLE IF NOT EXISTS lexical USING fts5(body, tokenize='porter unicode61');
    """)
    docs = []
    texts = []
    for i, f in enumerate(corpus):
        body = f["content"]
        docs.append((i, f["id"], body, hashlib.sha256(body.encode()).hexdigest()))
        for a, b in spans(body):
            texts.append((len(texts), i, a, b, body[a:b]))
    if not db.execute("SELECT count(*) FROM pointers").fetchone()[0]:
        with db:
            db.executemany("INSERT INTO files VALUES(?,?,?,?)", docs)
            db.executemany("INSERT INTO pointers VALUES(?,?,?,?)", (row[:4] for row in texts))
            db.executemany("INSERT INTO lexical(rowid,body) VALUES(?,?)", ((r[0] + 1, r[4]) for r in texts))
    assert db.execute("SELECT count(*) FROM pointers").fetchone()[0] == len(texts)
    db.close()
    full = np.lib.format.open_memmap(out / "vectors.npy", mode="w+", dtype="float32", shape=(len(texts), 384))
    with DenseEncoder(out / "embedding-cache.sqlite") as enc:
        for lo in range(0, len(texts), 360):
            full[lo : lo + 360] = enc.encode([s[4] for s in texts[lo : lo + 360]])
            if lo and lo % 7200 == 0:
                print(domain, lo, "of", len(texts), flush=True)
        full.flush()
        detail = dict(
            domain=domain,
            longDocs=len(docs),
            sourceCharacters=sum(len(r[2]) for r in docs),
            passages=len(texts),
            sourceSHA256=source_sha,
            inferred=enc.inferred,
            elapsedSeconds=time.perf_counter() - started,
            vectorsBytes=(out / "vectors.npy").stat().st_size,
            ftsAndSourceBytes=(out / "passages.sqlite").stat().st_size,
            implementation=study.filehash(Path(__file__)),
        )
    study.write_once(done, detail)
    print(detail, flush=True)


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--data", type=Path, required=True)
    c.add_argument("--target", type=Path, required=True)
    c.add_argument("--domains", choices=DOMAINS, nargs="+", required=True)
    a = c.parse_args()
    for d in a.domains:
        build(d, a.data, a.target)


if __name__ == "__main__":
    main()
