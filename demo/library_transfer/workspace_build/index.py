"""Freeze ordinary passage indices and a directory of original source regions before any held-out queries."""

import argparse
import gzip
import json
import re
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from demo.library_transfer.claim_evidence.reader import BatchEncoder
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import load, sha, wire
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.dense import DenseEncoder

from .intake import decode

HERE = Path(__file__).parent
OUT = study.RECORDS / "workspace-build"
INPUTS = study.RECORDS / "worksurface-input"
CACHE = Path("/private/tmp/library-public-bench/worksurface")
PANELS = ("product_manager", "backend_developer")
WIDTHS = (190, 425)


def materialize(panel):
    records = study.read(INPUTS / f"{panel}.json")["files"]
    root = OUT / panel / "intake"
    docs = []
    for r in sorted(records, key=lambda x: sha(x["path"])):
        p = root / (r["source_id"] + ".json.gz")
        ingested = load(p)
        assert ingested["id"] == r["source_id"] and ingested["revision"] == r["sha256"]
        atoms, pieces, cursor = [], [], 0
        raw_atoms = ingested["atoms"]
        exact = None
        if raw_atoms and all(a["location"]["type"] in ("text", "json") for a in raw_atoms):
            exact = decode((CACHE / "input" / panel / r["path"]).read_bytes())
        if not raw_atoms:
            raw_atoms = [
                dict(id="file", text=Path(r["path"]).name, kind="filename", location={"type": "filename"}, context=[])
            ]
        for raw in raw_atoms:
            value = raw["text"]
            if not value:
                continue
            loc = raw["location"]
            if exact is not None:
                start, end = loc["start"], loc["end"]
                original = exact[start:end]
                assert original == value or (loc["type"] == "json" and json.loads(original) == value)
            else:
                sep = "\n" if atoms else ""
                if atoms and "row" in loc:
                    prev = atoms[-1]["location"]
                    if all(prev.get(k) == loc.get(k) for k in ("type", "row", "sheet", "part", "table")):
                        sep = "\t" * min(16, max(1, loc["column"] - prev["column"]))
                pieces.extend((sep, value))
                start = cursor + len(sep)
                end = start + len(value)
                cursor = end
            atoms.append(
                dict(
                    id=raw["id"],
                    kind=raw["kind"],
                    start=start,
                    end=end,
                    context=raw["context"],
                    location=raw["location"],
                )
            )
        assert len({a["id"] for a in atoms}) == len(atoms)
        assert all(a["end"] <= b["start"] for a, b in zip(atoms, atoms[1:], strict=False))
        text = exact if exact is not None else "".join(pieces)
        docs.append(
            dict(
                id=r["source_id"],
                title=r["path"],
                text=text,
                revision=r["sha256"],
                format=ingested["format"],
                status=ingested["status"],
                atoms=atoms,
            )
        )
    return docs


def link_sources(docs):
    by_name = defaultdict(list)
    by_path = defaultdict(list)
    for i, d in enumerate(docs):
        by_name[Path(d["title"]).name.casefold()].append(i)
        by_path[d["title"].casefold()].append(i)
    names = sorted(by_name.keys() | by_path.keys(), key=lambda n: (-len(n), n))
    pattern = re.compile(
        r"(?<![\w./\\-])(?:\./)?(" + "|".join(re.escape(n) for n in names) + r")(?![\w/\\-]|\.\w)", re.I
    )
    for i, doc in enumerate(docs):
        prefix = Path(doc["title"]).parent
        for atom in doc["atoms"]:
            raw = doc["text"][atom["start"] : atom["end"]]
            ref = {}
            for m in pattern.finditer(raw):
                name = m[1].casefold()
                peer = str(prefix / name).casefold()
                candidates = by_path.get(peer, [])
                if not candidates and not m.group().startswith("./"):
                    candidates = by_path.get(name, []) or by_name.get(name, [])
                if len(candidates) != 1:
                    continue
                target = candidates[0]
                if target != i:
                    ref.setdefault(target, [atom["start"] + m.start(), atom["start"] + m.end()])
            if ref:
                atom["references"] = [[k, *v] for k, v in sorted(ref.items())]


def db_file(path, ddl, values):
    tmp = path.with_suffix(".building")
    with closing(sqlite3.connect(tmp)) as db:
        db.execute("DROP TABLE IF EXISTS item")
        db.execute(ddl)
        if values:
            db.executemany("INSERT INTO item VALUES (" + ",".join("?" for _ in values[0]) + ")", values)
        db.commit()
    tmp.replace(path)


def build(panel, lexical_only=False):
    dest = OUT / panel
    stage = dest / ("lexical-lock.json" if lexical_only else "index-lock.json")
    if not (dest / "intake/complete.json").exists():
        raise FileNotFoundError("The complete raw-file intake must finish before the index is sealed")
    directory = CACHE / "local-index-v1" / panel
    directory.mkdir(parents=True, exist_ok=True)
    design = dict(
        rawManifest=study.filehash(INPUTS / f"{panel}.json"),
        sourceIntake=study.filehash(dest / "intake/complete.json"),
        indexCode=study.filehash(Path(__file__)),
        protocol=study.filehash(HERE / "protocol.md"),
    )
    study.write_once(directory / "design.json", design)
    if stage.exists():
        lock = study.read(stage)
        assert all(study.filehash(directory / name) == digest for name, digest in lock["files"].items())
        return
    started = time.perf_counter()
    docs = materialize(panel)
    link_sources(docs)
    originals = directory / "documents.json.gz"
    raw = gzip.compress(wire(docs).encode(), mtime=0)
    if originals.exists() and originals.read_bytes() != raw:
        raise ValueError("Canonical originals changed between builds")
    if not originals.exists():
        originals.write_bytes(raw)
    files = [originals]
    fields, idx = [], []
    for i, d in enumerate(docs):
        atoms = {a["id"]: a for a in d["atoms"]}
        for j, a in enumerate(d["atoms"]):
            context = [atoms[k] for k in a["context"] if k in atoms]
            if not context and not a.get("references") and a["kind"] in ("text", "paragraph", "line"):
                continue
            original = d["text"][a["start"] : a["end"]]
            labels = "\n".join(d["text"][c["start"] : c["end"]] for c in context)
            fields.append((d["title"], labels, original))
            idx.append((i, j))
    fielddb = directory / "regions.sqlite"
    if not fielddb.exists():
        db_file(fielddb, "CREATE VIRTUAL TABLE item USING fts5(title,headers,body,tokenize='porter unicode61')", fields)
    fieldidx = directory / "regions.npy"
    np.save(fieldidx, np.asarray(idx, dtype=np.int32).reshape(-1, 2))
    files.extend((fielddb, fieldidx))
    statistics = {}
    encoder = None if lexical_only else DenseEncoder(CACHE / "local-index-v1/passage-cache.sqlite")
    try:
        for width in WIDTHS:
            win = []
            values = []
            for i, d in enumerate(docs):
                if not d["text"]:
                    continue
                for n in Source(d["text"]).windows(width, width // 10):
                    t = d["text"][n.lo : n.hi]
                    if t.strip():
                        win.append((i, n.lo, n.hi))
                        values.append(d["title"] + "\n" + t)
            pos = directory / f"passages-{width}.npy"
            db = directory / f"passages-{width}.sqlite"
            np.save(pos, np.asarray(win, dtype=np.int32).reshape(-1, 3))
            if not db.exists():
                db_file(
                    db, "CREATE VIRTUAL TABLE item USING fts5(body,tokenize='porter unicode61')", [(v,) for v in values]
                )
            files.extend((pos, db))
            if encoder is not None:
                vec = directory / f"vectors-{width}.npy"
                embeddings = BatchEncoder(encoder).encode(values) if values else encoder.encode([])
                np.save(vec, embeddings)
                files.append(vec)
            statistics[str(width)] = dict(windows=len(values), lexicalBytes=db.stat().st_size)
            print(panel, width, len(values), flush=True)
    finally:
        if encoder:
            encoder.close()
    counts = dict(
        documents=len(docs),
        readable=sum(d["status"] == "readable" for d in docs),
        regions=len(idx),
        sourceCharacters=sum(len(d["text"]) for d in docs),
        references=sum(len(a.get("references", ())) for d in docs for a in d["atoms"]),
    )
    study.write_once(
        stage,
        dict(
            **design,
            files={f.name: study.filehash(f) for f in files},
            counts=counts,
            indices=statistics,
            buildSeconds=time.perf_counter() - started,
        ),
    )
    print(panel, counts, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("--lexical-only", action="store_true")
    cli.add_argument("--wait", action="store_true")
    args = cli.parse_args()
    if args.wait:
        while not (OUT / args.panel / "intake/complete.json").exists():
            time.sleep(15)
    build(args.panel, args.lexical_only)
