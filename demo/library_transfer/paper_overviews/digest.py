"""Ingestion-time extractive section summaries, original passages, and equal-packing lexical controls."""

import json
import math
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval.study import check_sources
from demo.library_transfer.reader.engine import STOP, WORD, Hybrid, terms
from demo.library_transfer.scoped.reader import DocumentEngine

from .freeze import save, sha
from .select import OUT

NAMES = (
    "bm25Flat",
    "bm25Near",
    "bm25Diversify",
    "headings",
    "leadSummary",
    "centralSummary",
    "centralSummaryProtected",
)
HERE = Path(__file__).parent


class NoVectors:
    def encode(self, texts):
        return np.empty((len(texts), 0))


def ranked(db, query, size):
    words = terms(query)
    hits = []
    if words:
        expr = " OR ".join('"' + w + '"' for w in words[:64])
        pairs = db.execute("SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (expr,))
        hits = [i - 1 for (i,) in pairs]
    used = set(hits)
    return hits + [i for i in range(size) if i not in used]


def cosine(a, b):
    return sum(v * b.get(k, 0) for k, v in a.items())


def central(sentences, idf):
    if len(sentences) <= 3:
        return sentences
    vectors = []
    center = Counter()
    for sent in sentences:
        words = Counter(w for w in WORD.findall(sent.casefold()) if w not in STOP and len(w) > 2)
        v = {k: (1 + math.log(freq)) * idf[k] for k, freq in words.items()}
        length = math.sqrt(sum(x * x for x in v.values())) or 1
        v = {k: x / length for k, x in v.items()}
        vectors.append(v)
        center.update(v)
    length = math.sqrt(sum(x * x for x in center.values())) or 1
    center = {k: x / length for k, x in center.items()}
    focus = [cosine(v, center) for v in vectors]
    selected = []
    for _ in range(3):

        def score(i):
            redundancy = max((cosine(vectors[i], vectors[j]) for j in selected), default=0)
            return 0.72 * focus[i] - 0.28 * redundancy

        selected.append(max((i for i in range(len(vectors)) if i not in selected), key=score))
    return [sentences[i] for i in sorted(selected)]


def representations(e):
    sections = list(e.sections)
    data = {}
    df = Counter()
    for key in sections:
        group = e.sections[key]
        lines = sorted({e.atoms[k].line for k in group if not e.atoms[k].head})
        sentences = [s.strip() for n in lines for s in re.split(r"(?<=[.!?])\s+", e.lines[key[0]][n - 1]) if s.strip()]
        data[key] = sentences
        df.update(set(w for s in sentences for w in WORD.findall(s.casefold()) if w not in STOP and len(w) > 2))
    idf = {w: 1 + math.log((len(sections) + 1) / (f + 1)) for w, f in df.items()}
    indices = {k: [] for k in ("headings", "leadSummary", "centralSummary")}
    for key in sections:
        title = " / ".join(e.atoms[e.sections[key][0]].path)
        ss = data[key]
        indices["headings"].append(title)
        indices["leadSummary"].append(title + "\n" + " ".join(ss[:3])[:1400])
        indices["centralSummary"].append(title + "\n" + " ".join(central(ss, idf))[:1400])
    return (
        sections,
        {name: Hybrid(values, NoVectors()) for name, values in indices.items()},
        {name: sum(len(s.encode()) for s in values) for name, values in indices.items()},
    )


def views(row):
    doc = row["paper"] + ".md"
    index_start = time.perf_counter()
    e = DocumentEngine(OUT / "corpus", NoVectors(), doc)
    sections, indices, sizes = representations(e)
    index_ms = 1000 * (time.perf_counter() - index_start)
    original = {doc: (e.digests[doc], e.lines[doc])}
    owners = []
    for u in e.flat:
        counts = Counter(e.atoms[k].section for k in u.keys if not e.atoms[k].head)
        owners.append(counts.most_common(1)[0][0] if counts else u.section)
    outputs = {}
    for arm in NAMES:
        start = time.perf_counter()
        rank = ranked(e.flat_index.db, row["question"], len(e.flat))
        buckets = defaultdict(list)
        for j in rank:
            buckets[owners[j]].append(j)
        if arm == "bm25Flat":
            groups = [e.flat[j].keys for j in rank]
        elif arm == "bm25Near":
            groups = [
                list(range(max(0, e.flat[j].keys[0] - 2), min(len(e.atoms), e.flat[j].keys[-1] + 3))) for j in rank
            ]
        else:
            if arm == "bm25Diversify":
                order = list(buckets)
            else:
                name = "centralSummary" if arm.endswith("Protected") else arm
                order = [sections[i][1] for i in ranked(indices[name].db, row["question"], len(sections))]
                order = [sec for sec in order if sec in buckets]
            queue = [
                buckets[n][depth]
                for depth in range(max(map(len, buckets.values())))
                for n in order
                if depth < len(buckets[n])
            ]
            if arm == "centralSummaryProtected":
                queue = [rank[0], *queue]
            groups = [e.flat[j].keys for j in queue]
        view = e._pack(groups, 900)
        view["retrievalMs"] = (time.perf_counter() - start) * 1000
        check_sources(view, original, 900)
        outputs[arm] = view
    for index in indices.values():
        index.db.close()
    e.close()
    return dict(id=row["id"], views=outputs, sectionProjectionBytes=sizes, indexMs=index_ms, sectionCount=len(sections))


def main():
    out = OUT / "digest"
    lock = {
        "originalSource": sha(OUT / "freeze.json"),
        "crossLineSource": sha(OUT / "crossline-source-lock.json"),
        "retrieval": sha(Path(__file__)),
        "protocol": sha(HERE / "digest-protocol.md"),
        "evaluator": sha(HERE / "digest_report.py"),
    }
    save(out / "freeze.json", lock)
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    for n, r in enumerate(rows, 1):
        p = out / "receipts" / (r["id"] + ".json")
        if not p.exists():
            save(p, views(r))
        if n % 20 == 0 or n == len(rows):
            print(n, "verified paper digest packets", flush=True)


if __name__ == "__main__":
    main()
