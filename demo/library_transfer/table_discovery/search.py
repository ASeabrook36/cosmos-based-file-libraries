"""Locate tables from the question alone using standard hybrid search and source-declared field identities."""

import argparse
import gzip
import json
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence.reader import BatchEncoder
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import STOP, Hybrid
from demo.library_transfer.verified_table_ops.operation import Table

POOL = study.root_for("verified-table-operations")
OUT = study.root_for("whole-table-discovery")
HERE = Path(__file__).resolve().parent
TEMP = Path("/private/tmp/library-public-bench")
WORD = re.compile(r"[^\W_]+", re.UNICODE)


def words(value):
    return tuple(WORD.findall(unicodedata.normalize("NFKC", value).casefold()))


def ranks(values):
    return sorted(range(len(values)), key=lambda j: (-values[j], j))


class Fields:
    def __init__(self, tables):
        self.documents = len(tables)
        self.postings = defaultdict(lambda: defaultdict(set))
        for doc, (title, t) in enumerate(tables):
            self.insert(title, doc, -2, -2)
            for col, head in enumerate(t.head):
                self.insert(head, doc, -1, col)
            for row, cells in enumerate(t.rows):
                for col, value in enumerate(cells):
                    self.insert(value, doc, row, col)
        self.sizes = [(len(t.rows), len(t.head)) for _, t in tables]

    def insert(self, value, doc, row, col):
        key = words(value)
        if 1 <= len(key) <= 8 and any(w not in STOP for w in key):
            self.postings[key][doc].add((row, col))

    def lookup(self, question):
        query = words(question)
        hits = defaultdict(list)
        for i in range(len(query)):
            for j in range(min(8, len(query) - i), 0, -1):
                phrase = query[i : i + j]
                docs = self.postings.get(phrase)
                if not docs:
                    continue
                weight = math.log((1 + self.documents) / (len(docs) + 1)) * min(2.0, 1 + 0.3 * (j - 1))
                if j == 1 and phrase[0].isdecimal():
                    weight *= 0.45
                if weight > 0:
                    for doc, locations in docs.items():
                        hits[doc].append((weight, i, i + j, locations))
        return hits

    def score(self, hits, mode):
        scores = {}
        for d, matches in hits.items():
            chosen = []
            for item in sorted(matches, key=lambda x: (-x[0], x[1], -x[2])):
                if any(p[1] < item[2] and item[1] < p[2] for p in chosen):
                    continue
                chosen.append(item)
                if len(chosen) == 4:
                    break
            score = sum(p[0] for p in chosen)
            # Common short words alone do not authorize a changed search result.
            if score < 2.5:
                continue
            if mode != "fieldBlind":
                coordinates = []
                nr, nc = self.sizes[d]
                for _, _, _, places in chosen:
                    if mode == "displaced":
                        places = {
                            (r, (c + 1) % nc) if r == -1 else ((r + c) % max(1, nr), c) if r >= 0 else (r, c)
                            for r, c in places
                        }
                    coordinates.append(places)
                for i, places in enumerate(coordinates):
                    for j in range(i):
                        other = coordinates[j]
                        row1 = {r for r, c in places if r >= 0}
                        row2 = {r for r, c in other if r >= 0}
                        vals1 = {c for r, c in places if r >= 0}
                        vals2 = {c for r, c in other if r >= 0}
                        header1 = {c for r, c in places if r == -1}
                        header2 = {c for r, c in other if r == -1}
                        if row1 & row2 or header1 & vals2 or header2 & vals1:
                            score += 0.5 * min(chosen[i][0], chosen[j][0])
            scores[d] = score
        return scores


def fuse(order, second, weight):
    scores = np.zeros(len(order))
    scores[order] = 1 / (12 + np.arange(len(order)))
    if second:
        scores[second] += weight / (12 + np.arange(len(second)))
    return ranks(scores)


def run(panel):
    base, dest = POOL / panel, OUT / panel
    source_meta = {item["document"]: item for item in study.read(base / "documents.json")}
    docs = sorted(source_meta)
    # Route through a neutral file. Projection removes source IDs, titles, cohorts and answers from queries.
    neutral = [dict(id=r["id"], question=r["question"]) for r in study.read(base / "questions.json")]
    study.write_once(dest / "questions.json", neutral)
    files = [
        HERE / "protocol.md",
        Path(__file__),
        base / "documents.json",
        dest / "questions.json",
        POOL / "selection-lock.json",
        study.TRIAL / "reader/engine.py",
        study.TRIAL / "reader/dense.py",
        study.TRIAL / "verified_table_ops/operation.py",
    ]
    # The upstream calculation team may revise its planner. This search reads only the recorded TSV.
    study.write_once(
        dest / "reader-lock.json", dict(inputs={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files})
    )
    if (dest / "ranks.json").is_file():
        return
    t0 = perf_counter()
    tables = []
    for k in docs:
        t = Table.read(base / "tables" / (k + ".tsv"))
        assert t.sha == source_meta[k]["source"]["tsv"]["sha256"]
        tables.append((source_meta[k]["title"], t))
    fields = Fields(tables)
    field_seconds = perf_counter() - t0
    projection = [
        [list(key), [[d, sorted(loc)] for d, loc in posting.items()]] for key, posting in fields.postings.items()
    ]
    field_bytes = len(gzip.compress(json.dumps(projection, separators=(",", ":")).encode(), mtime=0))
    raw = {190: [], 425: []}
    owners = {190: [], 425: []}
    for i, (title, table) in enumerate(tables):
        src = Source(table.literal)
        for width in raw:
            for span in src.windows(width, width // 10):
                owners[width].append(i)
                raw[width].append(title + "\n" + table.literal[span.lo : span.hi])
    schemas = [title + "\n" + " | ".join(tab.head) for title, tab in tables]
    rows = []
    with DenseEncoder(TEMP / f"table-discovery-{panel}.sqlite") as encoder:
        ix = {}
        try:
            for k, docs_text in {**raw, "schema": schemas}.items():
                ix[k] = Hybrid(docs_text, BatchEncoder(encoder))
            for q in neutral:
                question = q["question"]
                t0 = perf_counter()
                vec = encoder.encode([question], cache=False)[0]
                encode_ms = (perf_counter() - t0) * 1000
                orders, ms = {}, {}
                for k, idx in ix.items():
                    t0 = perf_counter()
                    scores = idx.scores(question, vec)
                    if k == "schema":
                        o = ranks(scores)
                        label = "schema"
                    else:
                        o = list(dict.fromkeys(owners[k][i] for i in ranks(scores)))
                        label = f"flat{k}"
                    orders[label] = o
                    ms[label] = encode_ms + (perf_counter() - t0) * 1000
                orders["flatAndSchema"] = fuse(orders["flat190"], orders["schema"], 0.7)
                t0 = perf_counter()
                raw_hits = fields.lookup(question)
                lookup_ms = (perf_counter() - t0) * 1000
                strengths = {}
                for mode in ("fieldBlind", "linkedFields", "displaced"):
                    t0 = perf_counter()
                    fieldscore = fields.score(raw_hits, mode)
                    ranked = sorted(fieldscore, key=lambda d: (-fieldscore[d], d))
                    orders[mode] = fuse(orders["flat190"], ranked, 0.8)
                    ms[mode] = ms["flat190"] + lookup_ms + (perf_counter() - t0) * 1000
                    strengths[mode] = len(ranked)
                assert all(sorted(v) == list(range(len(docs))) for v in orders.values())
                rows.append(
                    dict(
                        id=q["id"],
                        orders={k: [docs[d] for d in v] for k, v in orders.items()},
                        ms=ms,
                        matchedDocs=strengths,
                    )
                )
            storage = {
                str(k): dict(
                    windows=len(raw[k]) if k in raw else len(tables),
                    vectors=idx.vectors.nbytes,
                    lexicalBytes=len(idx.db.serialize()),
                )
                for k, idx in ix.items()
            }
        finally:
            for idx in ix.values():
                idx.db.close()
    study.write_once(
        dest / "ranks.json",
        dict(
            rows=rows,
            storage=storage,
            fieldBuildSeconds=field_seconds,
            compressedFieldCoordinates=field_bytes,
            sourceTables=len(tables),
            code=study.filehash(dest / "reader-lock.json"),
        ),
    )
    print(panel, len(rows), "full table rankings sealed", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    run(cli.parse_args().panel)
