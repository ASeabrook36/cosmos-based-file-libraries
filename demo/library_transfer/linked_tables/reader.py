"""Search original table and prose fragments, optionally joining their scores along source-declared links."""

import argparse
import gzip
import json
from collections import defaultdict
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from time import perf_counter
from urllib.parse import unquote

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.natural_questions.retrieval import FixedVectors
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import subtract
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import prepare


@dataclass(frozen=True)
class Span:
    document: str
    start: int
    end: int


def store(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    if path.is_file():
        assert json.loads(gzip.decompress(path.read_bytes())) == json.loads(raw)
    else:
        temp = path.with_suffix(".pending")
        temp.write_bytes(gzip.compress(raw, mtime=0))
        temp.replace(path)


def one_line(value):
    return " ".join(str(value).split())


class Library:
    def __init__(self, selected):
        self.sources, self.titles, self.tables = {}, {}, {}
        self.flat, self.parts, self.edges, self.placebos = [], [], [], []
        self.allowed = defaultdict(set)
        self.passage_parts = {}
        self.origins = {}
        for rec in selected:
            self.ingest(rec)
        for doc, source in self.sources.items():
            self.flat.extend([(Span(doc, s.lo, s.hi),) for s in source.windows(190, 20)])

    def register(self, doc, title, lines, origin):
        text = "\n".join(lines)
        if doc in self.sources:
            assert text == self.sources[doc].text and title == self.titles[doc]
            return self.sources[doc]
        self.sources[doc] = Source(text)
        self.titles[doc] = title
        self.origins[doc] = origin
        return self.sources[doc]

    def ingest(self, rec):
        def load(key):
            raw = (prepare.CACHE / (rec[key] + ".json")).read_bytes()
            assert prepare.git_blob(raw) == rec[key]
            return json.loads(raw)

        tab, passages = load("tableBlob"), load("passageBlob")
        tid = rec["table"]
        doc = "table-" + prepare.sha(tid)[:12]
        native_rows = tab["data"]
        header = " | ".join(one_line(c[0]) for c in tab["header"])
        lines = [
            one_line(tab["title"]),
            one_line(tab["section_title"]),
            one_line(tab["intro"]),
            one_line(tab["section_text"]),
            header,
        ]
        lines.extend(" | ".join(one_line(c[0]) for c in row) for row in native_rows)
        src = self.register(doc, tab["title"], lines, dict(table=tid, blob=rec["tableBlob"]))
        self.allowed[tid].add(doc)
        head = Span(doc, src.lines[4], src.lines[4] + len(lines[4]))
        desc = Span(doc, 0, src.lines[4])
        self.parts.append((desc,))
        lookup = {}
        for key, body in sorted(passages.items()):
            if not body.strip():
                continue
            label = unquote(key.removeprefix("/wiki/")).replace("_", " ")
            aid = "article-" + prepare.sha(key + "\0" + body)[:12]
            article = self.register(aid, label, [label, body], dict(target=key, content=prepare.sha(body)))
            self.allowed[tid].add(aid)
            if aid not in self.passage_parts:
                ids = []
                for n in article.windows(190, 20):
                    ids.append(len(self.parts))
                    self.parts.append((Span(aid, n.lo, n.hi),))
                self.passage_parts[aid] = ids
            lookup[key] = aid
        linked = []
        rows = []
        for i, row in enumerate(native_rows):
            start = src.lines[5 + i]
            span = Span(doc, start, start + len(lines[5 + i]))
            if span.end <= span.start:
                rows.append(None)
                continue
            rid = len(self.parts)
            rows.append([span.start, span.end])
            self.parts.append((head, span))
            for key in sorted({link for cell in row for link in cell[1]}):
                if key in lookup:
                    linked.extend((rid, pid) for pid in self.passage_parts[lookup[key]])
        self.edges.extend(linked)
        if linked:
            targets = [p for _, p in linked]
            half = max(1, len(targets) // 2)
            moved = targets[half:] + targets[:half]
            self.placebos.extend((r, p) for (r, _), p in zip(linked, moved, strict=True))
        self.tables[tid] = dict(doc=doc, header=[head.start, head.end], rows=rows, links=lookup)

    def index_text(self, spans):
        src = self.sources[spans[0].document]
        return self.titles[spans[0].document] + "\n" + "\n".join(src.text[s.start : s.end] for s in spans)

    def card(self, s):
        src = self.sources[s.document]
        citation = f"[{s.document}:L{src.line(s.start)}-L{src.line(s.end - 1)}]"
        return f"{citation} {self.titles[s.document]}\n" + src.text[s.start : s.end]

    def pack(self, groups, cap):
        seen = defaultdict(list)
        accepted = []
        text = ""
        for part in chain.from_iterable(groups):
            if cap - tokens(text) < 16:
                break
            original = self.sources[part.document].text
            for start, end in subtract(part.start, part.end, seen[part.document]):
                if not original[start:end].strip():
                    continue
                prefix = text + ("\n\n" if text else "")

                def render(stop, doc=part.document, begin=start, opening=prefix):
                    return opening + self.card(Span(doc, begin, stop))

                if tokens(render(end)) > cap:
                    low, high = start, end
                    while low < high:
                        middle = (low + high + 1) // 2
                        if tokens(render(middle)) <= cap:
                            low = middle
                        else:
                            high = middle - 1
                    end = low
                if original[start:end].strip():
                    text = render(end)
                    seen[part.document].append((start, end))
                    accepted.append([part.document, start, end])
        assert tokens(text) <= cap
        return dict(tokens=tokens(text), ranges=accepted, sha256=prepare.sha(text))


class Index:
    def __init__(self, lib, encoder, parent=None, table=None):
        self.lib = lib
        self.indexes, self.part_ids = {}, {}
        for name, units in (("flat", lib.flat), ("parts", lib.parts)):
            ids = [i for i, group in enumerate(units) if table is None or group[0].document in lib.allowed[table]]
            vectors = FixedVectors(parent.indexes[name].vectors[ids]) if parent else encoder
            self.indexes[name] = Hybrid([lib.index_text(units[i]) for i in ids], vectors)
            self.part_ids[name] = np.array(ids)
        positions = {i: j for j, i in enumerate(self.part_ids["parts"])}
        self.links = {}
        for name, pairs in (("linked", lib.edges), ("relocated", lib.placebos)):
            self.links[name] = np.array(
                [(positions[r], positions[p]) for r, p in pairs if r in positions and p in positions], dtype=int
            ).reshape(-1, 2)

    def close(self):
        for ix in self.indexes.values():
            ix.db.close()

    def result(self, q, v):
        sc = {k: ix.scores(q, v) for k, ix in self.indexes.items()}

        def order(values):
            return np.argsort(-values, kind="stable")

        flat = self.part_ids["flat"][order(sc["flat"])]
        parts = self.part_ids["parts"]
        local_flat = self.part_ids["flat"]
        near = []
        for j in order(sc["flat"])[:150]:
            u = self.lib.flat[local_flat[j]]
            near.append(u)
            opts = [
                k
                for k in (j - 1, j + 1)
                if 0 <= k < len(local_flat) and self.lib.flat[local_flat[k]][0].document == u[0].document
            ]
            if opts:
                near.append(self.lib.flat[local_flat[max(opts, key=lambda k: sc["flat"][k])]])
        groups = dict(
            flat=[self.lib.flat[i] for i in flat[:180]],
            nearby=near,
            independent=[self.lib.parts[parts[i]] for i in order(sc["parts"])[:180]],
        )
        for name, pairs in self.links.items():
            scores = sc["parts"][pairs].sum(axis=1)
            groups[name] = [
                self.lib.parts[parts[pairs[i, 0]]] + self.lib.parts[parts[pairs[i, 1]]] for i in order(scores)[:180]
            ]
        return {f"{name}/{cap}": self.lib.pack(items, cap) for name, items in groups.items() for cap in (900, 1900)}


def run(panel):
    source = prepare.OUT / "selection.json"
    selected = study.read(source)["groups"][panel]
    root = prepare.OUT / panel
    root.mkdir(exist_ok=True)
    study.write_once(
        root / "freeze.json", dict(selection=study.filehash(source), program=study.filehash(Path(__file__)))
    )
    lib = Library(selected)
    store(
        root / "sources.json.gz",
        dict(
            texts={d: s.text for d, s in lib.sources.items()}, tables=lib.tables, origins=lib.origins, titles=lib.titles
        ),
    )
    with DenseEncoder(prepare.DATA / f"hybridqa-{panel}.sqlite") as enc:
        start = perf_counter()
        whole = Index(lib, enc)
        out = dict(
            indexSeconds=perf_counter() - start,
            documents=len(lib.sources),
            tables=len(lib.tables),
            counts={k: len(ix.vectors) for k, ix in whole.indexes.items()},
            vectorBytes={k: ix.vectors.nbytes for k, ix in whole.indexes.items()},
            ftsBytes={k: len(ix.db.serialize()) for k, ix in whole.indexes.items()},
            edgeCount=len(lib.edges),
            edgeArrayBytes=whole.links["linked"].nbytes,
            identicalPlacebo=sum(a == b for a, b in zip(lib.edges, lib.placebos, strict=True)),
        )
        if not (root / "costs.json").exists():
            study.write_once(root / "costs.json", out)
        try:
            for rec in selected:
                path = root / (prepare.sha(rec["id"])[:20] + ".json.gz")
                if path.exists():
                    continue
                q = rec["question"]
                vec = enc.encode([q], cache=False)[0]
                local = Index(lib, enc, whole, rec["table"])
                try:
                    rows = {k: ix.result(q, vec) for k, ix in (("library", whole), ("supplied", local))}
                finally:
                    local.close()
                store(path, dict(id=rec["id"], ranges=rows))
        finally:
            whole.close()
    print(panel, len(selected), "questions sealed", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
