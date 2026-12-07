"""Build an offline search index over the four original IBM MT-RAG collections."""

import argparse
import hashlib
import json
import sqlite3
import time
import zipfile
from collections import Counter
from pathlib import Path

REVISION = "e0970de1b1207c2a9506adf238e6e1a22037e38a"
BLOBS = {
    "clapnq": "304ab295ad4786b7005fa15b2a7db9c403ed91c3",
    "cloud": "7440f166da304c3a40bee68398fb94163114fb1e",
    "fiqa": "8a0e4b925881d206712e8be761eb5f5e38597231",
    "govt": "a1553d9b9e8e3486c26ff96e21368e5634df6bdf",
}
RAG = "e377d437b4a3f0ecb276bd02c696fb8fc40588e9"


def verify(path, expected):
    data = path.read_bytes()
    if hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != expected:
        raise ValueError(f"Archive differs from the pinned publication: {path}")


def line_key(value):
    return " ".join(value.casefold().split())


def blocks(body):
    """Non-overlapping spans of original characters. Preserve meaningful paragraph ends."""
    pos = 0
    while pos < len(body):
        end = min(pos + 1600, len(body))
        if end < len(body):
            for sep in ("\n\n", "\n", ". ", " "):
                cut = body.rfind(sep, pos + 750, end)
                if cut >= 0:
                    end = cut + len(sep)
                    break
        if body[pos:end].strip():
            yield pos, end
        pos = end


def build(folder, target):
    if target.exists():
        raise FileExistsError(target)
    pending = target.with_suffix(".pending")
    connection = sqlite3.connect(pending)
    connection.executescript("""
        CREATE TABLE docs(domain, id, parent, ordinal INTEGER, title, body, PRIMARY KEY(domain,id));
        CREATE INDEX parent_docs ON docs(domain,parent,ordinal);
        CREATE TABLE chunks(rowid INTEGER PRIMARY KEY, domain,id,start INTEGER,end INTEGER);
        CREATE INDEX chunk_locations ON chunks(domain,id,start,end);
        CREATE TABLE common(domain,line,docfreq INTEGER,PRIMARY KEY(domain,line));
    """)
    stats = {}
    for domain, blob in BLOBS.items():
        started = time.perf_counter()
        archive = folder / f"mtrag-{domain}.jsonl.zip"
        verify(archive, blob)
        connection.execute(f"CREATE VIRTUAL TABLE fts_{domain} USING fts5(title,body,tokenize='porter unicode61')")
        counts = Counter()
        chars = 0
        with zipfile.ZipFile(archive) as z, z.open(f"{domain}.jsonl") as f:
            for line in f:
                r = json.loads(line)
                name = r.get("document_id", r.get("_id"))
                body = r["text"]
                chars += len(body)
                title = r.get("title", "")
                parent, ordinal = name, 0
                if domain == "clapnq":
                    parent, offset = name.split("_")
                    ordinal = int(offset.split("-")[0])
                if domain == "cloud" and body.strip():
                    title = body.strip().splitlines()[0][:250]
                connection.execute(
                    "INSERT INTO docs VALUES (?,?,?,?,?,?)", (domain, name, parent, ordinal, title, body)
                )
                # Only short repeatedly printed lines can be a template. Leave all prose searchable.
                if domain in {"govt", "cloud"}:
                    counts.update({line_key(s) for s in body.splitlines() if 4 <= len(s.strip()) <= 140})
                for a, b in blocks(body):
                    row = connection.execute(
                        "INSERT INTO chunks(domain,id,start,end) VALUES(?,?,?,?)", (domain, name, a, b)
                    ).lastrowid
                    connection.execute(
                        f"INSERT INTO fts_{domain}(rowid,title,body) VALUES (?,?,?)",
                        (row, title, body[a:b].replace(chr(0), " ")),
                    )
        connection.executemany(
            "INSERT INTO common VALUES(?,?,?)", ((domain, s, n) for s, n in counts.items() if n >= 12)
        )
        connection.commit()
        n, docs = connection.execute(
            "SELECT count(*),count(DISTINCT parent) FROM docs WHERE domain=?", (domain,)
        ).fetchone()
        stats[domain] = dict(
            sourceRecords=n,
            originalDocuments=docs,
            originalCharacters=chars,
            indexedBlocks=connection.execute(f"SELECT count(*) FROM fts_{domain}").fetchone()[0],
            elapsedSeconds=round(time.perf_counter() - started, 2),
        )
        print(domain, stats[domain], flush=True)
    connection.close()
    pending.rename(target)
    return stats


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--archives", type=Path, required=True)
    c.add_argument("--database", type=Path, required=True)
    c.add_argument("--stats", type=Path, required=True)
    args = c.parse_args()
    stats = build(args.archives, args.database)
    args.stats.write_text(
        json.dumps(dict(revision=REVISION, collections=stats, bytes=args.database.stat().st_size), indent=2) + "\n"
    )
