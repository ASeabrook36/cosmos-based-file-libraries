"""Build restartable local hybrid filing indexes, preserving original page and character coordinates."""

import argparse
import fcntl
import gzip
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.dense import MODEL, DenseEncoder

from .prepare import HERE, OUT, TEMP, sha

WIDTHS = (190, 425)
BASE = TEMP / "index-v1"


def title(d):
    return " | ".join(str(d[k]) for k in ("company", "period", "kind", "id"))


@lru_cache(maxsize=6)
def pages(blob):
    with gzip.open(TEMP / "pages" / (blob + ".json.gz"), "rt") as f:
        result = json.load(f)
    assert result["blob"] == blob
    return result["pages"]


@contextmanager
def lock(path):
    BASE.mkdir(exist_ok=True)
    with (BASE / path).open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def dbpath(width):
    return BASE / f"base-{width}.sqlite"


def signature():
    return sha((study.filehash(HERE / "index.py") + study.filehash(OUT / "source-audit.json")
                + study.filehash(OUT / "documents.json") + study.filehash(Path(Source.__init__.__code__.co_filename))).encode())


def schema(db, seal):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS manifest(seal TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS processed(doc INTEGER PRIMARY KEY, elapsed REAL, count INTEGER);
        CREATE TABLE IF NOT EXISTS coords(i INTEGER PRIMARY KEY, doc INTEGER, page INTEGER, a INTEGER, b INTEGER);
        CREATE INDEX IF NOT EXISTS bydoc ON coords(doc, i);
        CREATE VIRTUAL TABLE IF NOT EXISTS item USING fts5(body, tokenize='porter unicode61');
    """)
    if not db.execute("SELECT 1 FROM manifest").fetchone():
        db.execute("INSERT INTO manifest VALUES (?)", (seal,))
        db.commit()
    assert db.execute("SELECT seal FROM manifest").fetchall() == [(seal,)]


def lexical():
    docs = study.read(OUT / "documents.json")
    sig = signature()
    with lock("lex.lock"):
        dbs = {w: sqlite3.connect(dbpath(w)) for w in WIDTHS}
        try:
            for db in dbs.values():
                schema(db, sig)
            for i, d in enumerate(docs):
                active = {w: db for w, db in dbs.items() if not db.execute(
                    "SELECT 1 FROM processed WHERE doc=?", (i,)).fetchone()}
                if not active:
                    continue
                started = time.perf_counter()
                rows = {w: [] for w in active}
                for pg, raw in enumerate(pages(d["gitBlob"])):
                    if not raw.strip():
                        continue
                    source = Source(raw)
                    for w in active:
                        for span in source.windows(w, w // 10):
                            s = " ".join(raw[span.lo:span.hi].split())
                            if s:
                                rows[w].append((pg, span.lo, span.hi, title(d) + "\n" + s))
                for w, db in active.items():
                    with db:
                        first = db.execute("SELECT coalesce(max(i),0)+1 FROM coords").fetchone()[0]
                        db.executemany("INSERT INTO coords VALUES(?,?,?,?,?)",
                                       ((j, i, pg, a, b) for j, (pg, a, b, _) in enumerate(rows[w], first)))
                        db.executemany("INSERT INTO item(rowid,body) VALUES(?,?)",
                                       ((j, s) for j, (_, _, _, s) in enumerate(rows[w], first)))
                        db.execute("INSERT INTO processed VALUES(?,?,?)", (i, time.perf_counter()-started, len(rows[w])))
                if i % 25 == 0:
                    print("Indexed file", i + 1, "of", len(docs), flush=True)
            stats = {}
            for w, db in dbs.items():
                n, files = db.execute("SELECT sum(count),count(*) FROM processed").fetchone()
                assert files == len(docs) and n == db.execute("SELECT count(*) FROM coords").fetchone()[0]
                stats[w] = dict(files=files, windows=n, bytes=dbpath(w).stat().st_size)
            study.write_once(OUT / "lexical-build.json", dict(seal=sig, widths=stats))
        finally:
            for db in dbs.values():
                db.close()


def dense(width):
    docs = study.read(OUT / "documents.json")
    folder = BASE / f"dense-{width}"
    folder.mkdir(parents=True, exist_ok=True)
    with lock(f"dense-{width}.lock"), sqlite3.connect(dbpath(width)) as db, DenseEncoder() as enc:
        ready = study.read(OUT / "lexical-build.json")
        assert ready["seal"] == signature()
        key = sha(enc.key + ready["seal"].encode())
        seal = folder / "signature"
        if seal.exists():
            assert seal.read_text() == key
        else:
            seal.write_text(key)
        count = 0
        timings = []
        for i in range(len(docs)):
            start = time.perf_counter()
            dest = folder / f"{i:04}.npy"
            rec = folder / f"{i:04}.json"
            n = db.execute("SELECT count FROM processed WHERE doc=?", (i,)).fetchone()[0]
            if rec.exists():
                prev = json.loads(rec.read_text())
                assert prev["rows"] == n and study.filehash(dest) == prev["sha"]
            else:
                rows = db.execute("SELECT item.body FROM coords JOIN item ON item.rowid=coords.i WHERE doc=? ORDER BY i",(i,))
                batches = []
                while group := rows.fetchmany(160):
                    batches.append(enc.encode([s for s, in group], cache=False))
                vec = np.concatenate(batches) if batches else np.empty((0,384), dtype="<f4")
                assert vec.shape == (n,384)
                with dest.with_suffix(".part").open("wb") as f:
                    np.save(f, vec, allow_pickle=False)
                os.replace(dest.with_suffix(".part"), dest)
                prev = dict(rows=n, sha=study.filehash(dest), seconds=time.perf_counter()-start)
                rec.with_suffix(".tmp").write_text(json.dumps(prev))
                os.replace(rec.with_suffix(".tmp"), rec)
            count += n
            timings.append(prev)
            if i % 20 == 0:
                print("Dense", width, "file", i + 1, "of", len(docs), "windows", count, flush=True)
        study.write_once(OUT / f"dense-build-{width}.json", dict(key=key, model=MODEL, files=len(docs),
                         windows=count, seconds=sum(r["seconds"] for r in timings),
                         bytes=sum(p.stat().st_size for p in folder.glob("*.npy")), receipts=timings))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["lexical", "dense"])
    parser.add_argument("--width", type=int, choices=WIDTHS)
    args = parser.parse_args()
    if args.stage == "lexical":
        lexical()
    elif args.width:
        dense(args.width)
    else:
        parser.error("dense requires --width")
