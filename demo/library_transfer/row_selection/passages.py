"""Compare ordinary original-row text passages with exact verified selections in KaggleDBQA."""

import argparse
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader.dense import MODEL, DenseEncoder
from demo.library_transfer.reader.engine import LEXICAL_WEIGHT, terms, tokens
from demo.library_transfer.sql_table_transfer import prepare as sql

from . import adapter, evaluate, selection

OUT = selection.OUT / "passage-comparison"
CACHE = sql.CACHE / "kaggle-row-passage-v1"
WIDTH = 425
BUDGETS = (700, 1900, 5000)
FIELDS = ("slotsAnywhere", "actualResultRows", "completeQueryProof")


def question_sets():
    sel = study.read(selection.OUT / "selection.json")
    shapes = study.read(selection.OUT / "programs.json")
    qs = {q["id"]: q for q in sel["rows"]}
    groups = defaultdict(list)
    for p in shapes["rows"]:
        if p["corpus"] == "KaggleDBQA" and p.get("plan"):
            q = qs[p["id"]]
            groups[q["db"], p["table"]].append(dict(**q, plan=p["plan"]))
    assert len(groups) == 10 and sum(map(len, groups.values())) == 21
    return sel, groups


def cache_path(db, t):
    return CACHE / (db + "--" + t)


def line(key, row, columns):
    return f"[R{key}] " + "; ".join(
        f"{c}: {evaluate.src_wire(evaluate.wire(v))}" for c, v in zip(columns, row, strict=True)
    )


def build(cx, db, tab, sha):
    folder = cache_path(db, tab)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "passages.sqlite"
    data = sqlite3.connect(path)
    data.execute("CREATE TABLE IF NOT EXISTS seal(version TEXT NOT NULL)")
    got = data.execute("SELECT version FROM seal").fetchone()
    version = sql.digest(sha + str(WIDTH) + study.filehash(Path(__file__)))
    if got:
        assert got == (version,)
        return data
    start = perf_counter()
    with data:
        data.executescript(
            "CREATE TABLE IF NOT EXISTS rowdata(k INTEGER PRIMARY KEY, body TEXT NOT NULL);CREATE VIRTUAL TABLE IF NOT EXISTS passage USING fts5(body);CREATE TABLE IF NOT EXISTS bounds(i INTEGER PRIMARY KEY,lo INTEGER,hi INTEGER)"
        )
        assert data.execute("SELECT count(*) FROM bounds").fetchone()[0] == 0
        cols = evaluate.schema(cx)[tab]
        chunk = []
        nt = 0
        idx = 0
        keys = []
        rr = []
        pp = []
        bb = []

        def flush():
            data.executemany("INSERT INTO rowdata VALUES(?,?)", rr)
            rr.clear()
            data.executemany("INSERT INTO passage(rowid,body) VALUES(?,?)", pp)
            pp.clear()
            data.executemany("INSERT INTO bounds VALUES(?,?,?)", bb)
            bb.clear()

        def finish():
            nonlocal idx
            if chunk:
                idx += 1
                pp.append((idx, db + " " + tab + "\n" + "\n".join(v[1] for v in chunk)))
                bb.append((idx, chunk[0][0], chunk[-1][0]))

        for rec in cx.execute("SELECT _rowid_,* FROM " + sql.quote(tab) + " ORDER BY _rowid_"):
            key = rec[0]
            text = line(key, rec[1:], cols)
            n = tokens(text) + 1
            rr.append((key, text))
            keys.append(key)
            if chunk and nt + n > WIDTH:
                finish()
                chunk = chunk[-1:] if len(chunk) > 1 and chunk[-1][2] + n <= WIDTH else []
                nt = sum(v[2] for v in chunk)
            chunk.append((key, text, n))
            nt += n
            if len(rr) >= 1500:
                flush()
        finish()
        flush()
        assert len(keys) == len(set(keys))
        data.execute("INSERT INTO seal VALUES(?)", (version,))
    study.write_once(
        OUT / "indexes" / (folder.name + ".json"),
        dict(
            originalSHA=sha,
            rows=len(keys),
            passages=idx,
            buildSeconds=perf_counter() - start,
            code=study.filehash(Path(__file__)),
            width=WIDTH,
        ),
    )
    return data


def rank_lex(db, q):
    words = terms(q)[:64]
    n = db.execute("SELECT count(*) FROM bounds").fetchone()[0]
    scores = np.zeros(n, np.float64)
    if words:
        expr = " OR ".join('"' + s.replace('"', '""') + '"' for s in words)
        found = np.fromiter(
            (
                r[0] - 1
                for r in db.execute(
                    "SELECT rowid FROM passage WHERE passage MATCH ? ORDER BY bm25(passage),rowid", (expr,)
                )
            ),
            dtype=np.int64,
        )
        scores[found] = LEXICAL_WEIGHT / (12 + np.arange(len(found)))
    return scores, np.argsort(-scores, kind="stable")


def representations(db, encoder, indices):
    out = []
    for offset in range(0, len(indices), 128):
        ids = indices[offset : offset + 128]
        text = [db.execute("SELECT body FROM passage WHERE rowid=?", (int(i) + 1,)).fetchone()[0] for i in ids]
        out.append(encoder.encode(text, cache=False))
    return np.vstack(out)


def hybrid(db, enc, lo, prior, q, full, folder):
    start = perf_counter()
    if full:
        p = folder / "full-vectors.npy"
        if not p.exists():
            size = len(lo)
            m = np.lib.format.open_memmap(p.with_suffix(".part"), mode="w+", dtype="<f4", shape=(size, 384))
            for at in range(0, size, 128):
                ids = np.arange(at, min(size, at + 128))
                m[ids] = representations(db, enc, ids)
            m.flush()
            del m
            p.with_suffix(".part").replace(p)
        ids = np.arange(len(lo))
        v = np.load(p, mmap_mode="r")
    else:
        ids = lo[:128]
        v = representations(db, enc, ids)
    qv = enc.encode([q], cache=False)[0]
    dense = ids[np.argsort(-(v @ qv), kind="stable")]
    score = prior.copy()
    score[dense] += (1 - LEXICAL_WEIGHT) / (12 + np.arange(len(dense)))
    return np.argsort(-score, kind="stable"), perf_counter() - start


def pack(idx, table, order, b, near):
    inverse = np.empty_like(order)
    inverse[order] = np.arange(len(order))
    marked = {}
    header = f"[S1] {table} — original rows\n"
    text = header
    for pointer in order[:128]:
        group = [int(pointer)]
        if near:
            neighbors = [i for i in (group[0] - 1, group[0] + 1) if 0 <= i < len(order)]
            if neighbors:
                group.append(min(neighbors, key=lambda i: inverse[i]))
        for i in group:
            first, last = idx.execute("SELECT lo,hi FROM bounds WHERE i=?", (i + 1,)).fetchone()
            for k, rowtext in idx.execute(
                "SELECT k,body FROM rowdata WHERE k BETWEEN ? AND ? ORDER BY k", (first, last)
            ):
                if k not in marked:
                    candidate = text + rowtext + "\n"
                    if tokens(candidate) <= b:
                        marked[k] = True
                        text = candidate
            if tokens(text) >= b - 2:
                break
        if tokens(text) >= b - 2:
            break
    return dict(rows=list(marked), tokens=tokens(text), textSHA=sql.digest(text))


def gold(cx, tab, q):
    plan = q["plan"]
    inspected = adapter.inspect(cx.cursor(), tab)
    parsed = adapter.compile_query(inspected, adapter.normalize(inspected, plan))
    cols = evaluate.schema(cx)[tab]
    selected = [sql.quote(cols[i]) for i in plan["select"]]
    order = plan.get("order", [])
    sorting = ",".join(sql.quote(cols[k["column"]]) + (" DESC" if k["descending"] else " ASC") for k in order)
    sql_ = (
        f"SELECT _rowid_,{','.join(selected)}"
        + parsed.from_where
        + " ORDER BY "
        + (sorting + "," if sorting else "")
        + "_rowid_"
    )
    candidates = defaultdict(list)
    result = []
    seen = set()
    for key, *vv in cx.execute(sql_, parsed.parameters):
        val = tuple(vv)
        if plan.get("distinct"):
            candidates[val].append(key)
            if val in seen:
                continue
            seen.add(val)
        elif len(result) < plan.get("limit", 2**63 - 1):
            candidates[val].append(key)
        if len(result) < plan.get("limit", 2**63 - 1):
            result.append(val)
    _, original = evaluate.original(cx, q["query"], tab)
    if order:
        assert list(map(list, result)) == original
    else:
        assert Counter(result) == Counter(map(tuple, original))
    field_equal = {p["column"] for p in plan.get("filters", []) if p["operator"] == "eq" and p["value"] is not None}
    primary = [r[1] for r in cx.execute("PRAGMA table_info(" + sql.quote(tab) + ")") if r[5]]
    unq = bool(primary) and all(cols.index(k) in field_equal for k in primary)
    for ix in cx.execute("PRAGMA index_list(" + sql.quote(tab) + ")"):
        if ix[2] and not ix[4]:
            names = [v[2] for v in cx.execute("PRAGMA index_info(" + sql.quote(ix[1]) + ")")]
            unq = unq or bool(names) and all(k in cols and cols.index(k) in field_equal for k in names)
    return result, candidates, unq


def measure(cx, tab, q, ref, locations, unique, packet, n):
    shown = set(packet["rows"])
    rows = []
    if shown:
        ids = ",".join("?" for _ in shown)
        rows = cx.execute(
            "SELECT _rowid_,* FROM " + sql.quote(tab) + " WHERE _rowid_ IN (" + ids + ")", sorted(shown)
        ).fetchall()
        assert {r[0] for r in rows} == shown
    need = Counter(ref)
    # Value-only keeps typed values, multiplicity and shared rows for multicolumn answers; original field identity is ignored.
    counts = Counter()
    for _, *r in rows:
        universe = set(r)
        for key in need:
            if all(v in universe for v in key):
                counts[key] += 1
    loose = all(counts[k] >= nr for k, nr in need.items())
    precise = all(len(shown.intersection(locations[k])) >= nr for k, nr in need.items())
    return dict(
        slotsAnywhere=bool(ref) and loose,
        actualResultRows=bool(ref) and precise,
        completeQueryProof=(len(shown) == n or bool(unique and ref and precise)),
        goldRowCount=len(ref),
        visibleRows=len(rows),
    )


def run(kind):
    sel, groups = question_sets()
    OUT.mkdir(exist_ok=True)
    lock = dict(
        protocol=study.filehash(Path(__file__).with_name("passage-protocol.md")),
        code=study.filehash(Path(__file__)),
        kaggleSelection=study.filehash(selection.OUT / "programs.json"),
        adapter=study.filehash(Path(adapter.__file__)),
        denseModel=MODEL,
        groups={db + "#" + t: [q["id"] for q in qs] for (db, t), qs in groups.items()},
        budgets=BUDGETS,
    )
    study.write_once(OUT / "design.json", lock)
    enc = DenseEncoder() if kind != "bm25" else None
    try:
        for (db, tab), qs in sorted(groups.items(), key=lambda z: (len(z[1]), z[0])):
            inf = sel["databaseRevisions"][db]
            src = evaluate.database_path(db, inf)
            assert study.filehash(src) == inf["sha256"]
            dest = OUT / kind / (db + "--" + tab + ".json")
            if dest.exists():
                continue
            with closing(sql.connect(src)) as cx, closing(build(cx, db, tab, inf["sha256"])) as ix:
                n = ix.execute("SELECT count(*) FROM rowdata").fetchone()[0]
                print(kind, db, tab, n, "original rows", flush=True)
                entries = []
                for q in qs:
                    t = perf_counter()
                    prior, o = rank_lex(ix, q["question"])
                    elapsed = perf_counter() - t
                    if enc:
                        o, seconds = hybrid(ix, enc, o, prior, q["question"], kind == "hybrid", cache_path(db, tab))
                        elapsed += seconds
                    ref, witness, unique = gold(cx, tab, q)
                    methods = {}
                    for b in BUDGETS:
                        methods[b] = {}
                        for near in (False, True):
                            p = pack(ix, tab, o, b, near)
                            methods[b]["near" if near else "flat"] = dict(
                                packet=p, measure=measure(cx, tab, q, ref, witness, unique, p, n)
                            )
                    entries.append(
                        dict(
                            id=q["id"],
                            source=tab,
                            rankSHA=sql.digest(o.astype("<i4").tobytes()),
                            verifiedResultSHA=sql.digest(evaluate.src_wire(ref)),
                            uniqueDeclaredLookup=unique,
                            referenceRows=len(ref),
                            retrievalSeconds=elapsed,
                            methods=methods,
                        )
                    )
                study.write_once(
                    dest, dict(originalSHA=inf["sha256"], design=study.filehash(OUT / "design.json"), questions=entries)
                )
    finally:
        if enc:
            enc.close()
    print("Captured", kind, flush=True)


if __name__ == "__main__":
    prog = argparse.ArgumentParser(description=__doc__)
    prog.add_argument("kind", choices=["bm25", "rerank128", "hybrid"])
    run(prog.parse_args().kind)
