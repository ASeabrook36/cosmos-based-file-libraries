"""Search full files, complete authored sections or native HTML blocks with equal source budgets."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from demo.library_transfer.direct_sections.index import markdown_nodes
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Node, Source, shuffled
from demo.library_transfer.paper_tree.pack import Packet, subtract
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import HEADING, Hybrid

from . import prepare

METHODS = ("fine", "fixed500", "fixed5000", "sections", "shiftedSections", "blocks", "shiftedBlocks")
ARMS = (*METHODS, "nearby")


def ranges(text, meta):
    src = Source(text)
    allnodes = markdown_nodes(src)
    flat = []
    headstarts = {p for p, line in zip(src.lines, text.splitlines(), strict=False) if HEADING.match(line)}
    heads = sorted({0, *headstarts})
    stops = heads[1:] + [len(text)]
    for a, b in zip(heads, stops, strict=True):
        found = next((n for n in allnodes if n.lo == a and n.hi == b), None)
        path = found.path if found and found.path else ("preamble",)
        flat.append(Node(a, b, path, len(path)))
    _, moved = shuffled(flat)
    # Partition by largest original top-level printed paragraph, list or table and retain all uncovered text.
    blocks = []
    pos = 0
    for a, b in sorted(meta["units"], key=lambda p: (p[0], -p[1])):
        if a < pos:
            continue
        if a > pos:
            blocks.append(Node(pos, a))
        blocks.append(Node(a, b))
        pos = b
    if pos < len(text):
        blocks.append(Node(pos, len(text)))
    lengths = [n.hi - n.lo for n in blocks]
    offset = len(lengths) // 2
    pos = 0
    artificial = []
    for length in lengths[offset:] + lengths[:offset]:
        artificial.append(Node(pos, pos + length))
        pos += length
    assert pos == len(text)
    return src, dict(
        fine=src.windows(190, 20),
        fixed500=src.windows(500, 50),
        fixed5000=src.windows(5000, 500),
        sections=allnodes,
        shiftedSections=moved,
        blocks=blocks,
        shiftedBlocks=artificial,
    )


def scope_map(root, docs, questions, panel):
    key = {meta["title"]: doc for doc, meta in docs.items()}
    shard = "00000" if panel == "A" else "00001"
    known = {}
    for q in (
        pq.ParquetFile(prepare.DATA / f"nq-official-{shard}.parquet").read(columns=["id", "document.title"]).to_pylist()
    ):
        qid = "nq-" + q["id"].replace("-", "n")
        if qid in questions:
            known[qid] = key[q["document"]["title"]]
    assert known.keys() == questions.keys()
    study.write_once(root / "scope.json", known)
    return known


class FixedVectors:
    def __init__(self, vectors):
        self.vectors = vectors

    def encode(self, texts):
        assert len(texts) == len(self.vectors)
        return self.vectors


class Library:
    def __init__(self, root, docs, encoder):
        self.src = {}
        self.rows = defaultdict(list)
        self.spans = {}
        self.index = {}
        self.scoped = {}
        self.cost = {}
        for doc, meta in sorted(docs.items()):
            text = (root / "corpus" / doc).read_text()
            assert prepare.h(text) == meta["textSHA256"]
            src, methods = ranges(text, meta)
            self.src[doc] = src
            for name, nodes in methods.items():
                begin = len(self.rows[name])
                self.rows[name].extend((doc, n) for n in nodes)
                self.spans[doc, name] = (begin, begin + len(nodes))
        self.titles = {d: m["title"] for d, m in docs.items()}
        for method, rows in self.rows.items():
            start = perf_counter()
            texts = self.texts(rows)
            index = Hybrid(texts, encoder)
            self.index[method] = index
            self.cost[method] = dict(
                records=len(rows),
                vectors=index.vectors.nbytes,
                ftsBytes=len(index.db.serialize()),
                sourceIndexBytes=sum(len(s.encode()) for s in texts),
                buildSeconds=perf_counter() - start,
            )
            print(root.name, method, "indexed", len(rows), "records", flush=True)

    def texts(self, rows):
        return [self.titles[doc] + "\n" + self.src[doc].text[n.lo : n.hi] for doc, n in rows]

    def rank(self, query, vector, doc=None):
        results = {}
        for k, global_index in self.index.items():
            lower = 0
            if doc is None:
                ix = global_index
            else:
                lower, upper = self.spans[doc, k]
                if (doc, k) not in self.scoped:
                    self.scoped[doc, k] = Hybrid(
                        self.texts(self.rows[k][lower:upper]), FixedVectors(global_index.vectors[lower:upper])
                    )
                ix = self.scoped[doc, k]
            scores = ix.scores(query, vector)
            order = np.argsort(-scores, kind="stable") + lower
            results[k] = list(zip(order.tolist(), scores[order - lower].tolist(), strict=True))
        return results

    def clear_scope(self):
        for ix in self.scoped.values():
            ix.db.close()
        self.scoped.clear()

    def close(self):
        self.clear_scope()
        for ix in self.index.values():
            ix.db.close()

    def packets(self, rank):

        anchors = defaultdict(list)
        for i, _ in rank["fine"]:
            doc, n = self.rows["fine"][i]
            anchors[doc].append(n)
        result = {}
        for arm in ARMS:
            k = "fine" if arm == "nearby" else arm
            order = [i for i, _ in rank[k]]
            if arm == "nearby":
                neighbor = []
                scores = dict(rank[k])
                docs = self.rows[k]
                for i in order:
                    neighbor.append(i)
                    adjacent = [j for j in (i - 1, i + 1) if j in scores and docs[j][0] == docs[i][0]]
                    if adjacent:
                        neighbor.append(max(adjacent, key=scores.get))
                order = list(dict.fromkeys(neighbor))
            for cap in (900, 5500):
                used = 0
                parts = []
                previous = {}
                ranges = []
                for i in order:
                    doc, node = self.rows[k][i]
                    p = previous.setdefault(doc, Packet(self.src[doc], doc, cap))
                    p.used = used
                    p.parts = parts
                    if not subtract(node.lo, node.hi, p.spans):
                        continue
                    anchor = next(x for x in anchors[doc] if x.lo < node.hi and x.hi > node.lo)
                    size = len(p.spans)
                    if not p.full(node, anchor):
                        p.crop(node, anchor)
                    ranges.extend([doc, a, b] for a, b in p.spans[size:])
                    used = p.used
                    if cap - used < 15:
                        break
                result[f"{arm}/{cap}"] = dict(ranges=ranges, tokens=used, visibleSHA256=prepare.h("\n\n".join(parts)))
        return result


def run(panel):
    root = prepare.OUT / panel
    doc = study.read(root / "documents.json")
    qs = {r["id"]: r["question"] for r in study.read(root / "questions.json")}
    scope = scope_map(root, doc, qs, panel)
    seal = study.read(prepare.OUT / "source-lock.json")
    assert all(study.filehash(root / k) == v for k, v in seal["panels"][panel]["receipts"].items())
    lock = {
        p.name: study.filehash(p)
        for p in [Path(__file__), Path(prepare.__file__), Path(__file__).with_name("protocol.md")]
    }
    study.write_once(
        root / "reader-lock.json",
        dict(
            source=study.filehash(prepare.OUT / "source-lock.json"),
            implementation=lock,
            arms=list(ARMS),
            caps=[900, 5500],
        ),
    )
    dest = root / "openings"
    dest.mkdir(exist_ok=True)
    with DenseEncoder(prepare.DATA / f"nq-vector-{panel}.sqlite") as enc:
        lib = Library(root, doc, enc)
        if not (root / "index-cost.json").exists():
            study.qc.save(root / "index-cost.json", lib.cost)
        try:
            for q, text in qs.items():
                out = dest / (q + ".json.gz")
                if out.exists():
                    continue
                v = enc.encode([text], cache=False)[0]
                global_rank = lib.rank(text, v)
                predicted = lib.rows["fine"][global_rank["fine"][0][0]][0]
                rows = {"library": lib.packets(global_rank)}
                sdocs = {}
                for tag, name in [("selected", predicted), ("supplied", scope[q])]:
                    if name not in sdocs:
                        sdocs[name] = lib.packets(lib.rank(text, v, name))
                    rows[tag] = sdocs[name]
                lib.clear_scope()
                obj = dict(question=q, predictedFile=predicted, scopes=rows)
                tmp = out.with_suffix(".pending")
                tmp.write_bytes(gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), mtime=0))
                tmp.replace(out)
        finally:
            lib.close()
    print(panel, "sealed", len(qs), "openings", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices="AB")
    run(p.parse_args().panel)
