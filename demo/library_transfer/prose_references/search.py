"""Search complete mixed libraries and pack only source-verified prose into a common evidence allowance."""

import argparse
from collections import defaultdict
from functools import cache
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import subtract
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import prepare

ARMS = ("flat", "nearby", "wide500", "wide500Nearby", "previous", "moved", "resolved")
BUDGETS = (160, 500)


def contains(ranges, d, a, b):
    return not subtract(a, b, [(x, y) for doc, x, y in ranges if doc == d])


def pack(docs, spans, cap):
    used = defaultdict(list)
    parts, addresses = [], []

    def render(d, a, b):
        return f"[S{len(parts) + 1}] {docs[d]['title']}\n" + docs[d]["text"][a:b]

    for doc, lo, hi in spans:
        for a, b in subtract(lo, hi, used[doc]):
            prefix = "\n\n".join(parts) + ("\n\n" if parts else "")
            if tokens(prefix) + 7 >= cap:
                break
            if tokens(prefix + render(doc, a, b)) > cap:
                low, high = a, b
                while low < high:
                    mid = (low + high + 1) // 2
                    if tokens(prefix + render(doc, a, mid)) <= cap:
                        low = mid
                    else:
                        high = mid - 1
                b = low
            if docs[doc]["text"][a:b].strip():
                parts.append(render(doc, a, b))
                used[doc].append((a, b))
                addresses.append((doc, a, b))
        if parts and tokens("\n\n".join(parts)) >= cap - 8:
            break
    text = "\n\n".join(parts)
    count = tokens(text)
    assert count <= cap
    return dict(ranges=addresses, tokens=count, sha=study.qc.digest(text.encode()))


class PassageRank:
    def __init__(self, docs, size, overlap, encoder):
        self.docs = docs
        self.windows = []
        self.indices = {}
        texts = []
        by_doc = {}
        for d, r in docs.items():
            start = len(texts)
            for w in Source(r["text"]).windows(size, overlap):
                self.windows.append((d, w.lo, w.hi))
                texts.append(r["title"] + "\n" + r["text"][w.lo : w.hi])
            by_doc[d] = list(range(start, len(texts)))
        self.indices[None] = (Hybrid(texts, encoder), list(range(len(texts))))
        for d, ids in by_doc.items():
            self.indices[d] = (Hybrid([texts[i] for i in ids], encoder), ids)

    def query(self, q, vector, doc):
        search, ids = self.indices[doc]
        score = search.scores(q, vector)
        return [ids[i] for i in np.argsort(-score, kind="stable")]

    def sequence(self, order, neighbors):
        rank = {n: i for i, n in enumerate(order)}
        for i in order:
            w = self.windows[i]
            yield w
            if neighbors:
                others = [j for j in (i - 1, i + 1) if j in rank and self.windows[j][0] == w[0]]
                if others:
                    yield self.windows[min(others, key=rank.get)]

    def close(self):
        for index, _ in self.indices.values():
            index.db.close()


def wide_order(rank, order, near, fine, fine_order, cap):
    # Give an oversized 500-token hit the same fine-passage locator for both wide controls.
    for d, a, b in rank.sequence(order, near):
        if tokens(rank.docs[d]["text"][a:b]) + tokens(rank.docs[d]["title"]) + 6 <= cap:
            yield d, a, b
            continue
        _, x, y = next(
            fine.windows[i]
            for i in fine_order
            if fine.windows[i][0] == d and fine.windows[i][1] < b and fine.windows[i][2] > a
        )
        center = (max(a, x) + min(b, y)) // 2
        src = rank.docs[d]["text"]
        width = min(center - a, b - center)
        lo = max(a, center - width)
        if tokens(src[lo:center]) > cap // 2 or lo == center:
            lo = center
        if lo == center:
            left, right = a, center
            while left < right:
                middle = (left + right) // 2
                if tokens(src[middle:center]) > cap // 2:
                    left = middle + 1
                else:
                    right = middle
            lo = left
        yield d, lo, b


def intervene(docs, structures, first, originals, cap, flat):
    d, a, b = first
    z = structures[d]
    ss = z["sentences"]
    source = docs[d]["text"]

    @cache
    def cost(n):
        x, y = ss[n]
        return tokens(f"[S1] {docs[d]['title']}\n" + source[x:y])

    for e in sorted(z["edges"], key=lambda r: (-r["score"], r["mention"][0])):
        m, n = e["mention"]
        if not (a <= m < n <= b) or contains(flat["ranges"], d, *e["name"]):
            continue
        target = e["target"]
        if cost(target) > cap // 3:
            continue
        xv, yv = ss[target]
        resolved = pack(docs, [(d, xv, yv), *originals], cap)
        if not contains(resolved["ranges"], d, m, n):
            continue
        previous = e["source"] - 1
        eligible = sorted(
            {
                r["target"]
                for r in z["edges"]
                if r["target"] != target
                and not (a < ss[r["target"]][1] and b > ss[r["target"]][0])
                and cost(r["target"]) <= cap // 3
            }
        )
        # Fixed document-local destination permutation with an identity case when no alternative fits.
        ids = sorted({target, *eligible})
        moved = ids[(ids.index(target) + max(1, len(ids) // 2)) % len(ids)]
        matched = {}
        for arm, num in (("previous", previous), ("moved", moved)):
            x, y = ss[num]
            if cost(num) > cap // 3:
                cut = pack(docs, [(d, x, y)], cap // 3)["ranges"]
                span = cut[:1]
            else:
                span = [(d, x, y)]
            matched[arm] = pack(docs, [*span, *originals], cap)
        return {**matched, "resolved": resolved}, dict(doc=d, **e, moved=moved, previous=previous)
    return dict.fromkeys(("resolved", "previous", "moved"), flat), None


def run(panel):
    base = prepare.OUT / panel
    docs = study.read(base / "documents.json")
    questions = study.read(base / "questions.json")
    scope = study.read(base / "scope.json")
    inputs = study.read(base / "selection.json")
    assert inputs["inputs"]["documents.json"] == study.filehash(base / "documents.json")
    assert inputs["inputs"]["questions.json"] == study.filehash(base / "questions.json")
    ing = study.read(base / "ingestion.json")
    structures = {d: study.read(base / "inferred" / (d + ".json")) for d in docs}
    assert all(
        r["source"] == docs[d]["sha256"] and r["implementation"] == ing["implementation"] for d, r in structures.items()
    )
    seal = dict(
        selection=study.filehash(base / "selection.json"),
        scope=study.filehash(base / "scope.json"),
        implementation=study.filehash(Path(__file__)),
        ingestion=ing["implementation"],
        protocol=study.filehash(prepare.HERE / "protocol.md"),
        arms=list(ARMS),
        budgets=list(BUDGETS),
    )
    study.write_once(base / "search-lock.json", seal)
    if (base / "complete.json").is_file():
        complete = study.read(base / "complete.json")
        assert complete["packets"] == study.filehash(base / "packets.json.gz")
        assert complete["queries"] == len(questions)
        return
    with DenseEncoder(prepare.DATA / f"prose-references-{panel}.sqlite") as enc:
        start = perf_counter()
        fine = PassageRank(docs, 100, 15, enc)
        wide = PassageRank(docs, 500, 50, enc)
        ms = (perf_counter() - start) * 1000
        timings = []
        results = []
        for q in questions:
            t0 = perf_counter()
            vector = enc.encode([q["question"]], cache=False)[0]
            qms = (perf_counter() - t0) * 1000
            cases = {}
            for where, d in (("library", None), ("file", scope[q["id"]])):
                start = perf_counter()
                order = fine.query(q["question"], vector, d)
                ranking_ms = (perf_counter() - start) * 1000
                original = list(fine.sequence(order, False))[:20]
                near = list(fine.sequence(order, True))[:24]
                longer = wide.query(q["question"], vector, d)
                for cap in BUDGETS:
                    t0 = perf_counter()
                    flat = pack(docs, original, cap)
                    flat_ms = (perf_counter() - t0) * 1000
                    t0 = perf_counter()
                    derived, edge = intervene(docs, structures, original[0], original, cap, flat)
                    edge_ms = (perf_counter() - t0) * 1000
                    rows = dict(flat=flat, nearby=pack(docs, near, cap), **derived)
                    for arm, neighbors in (("wide500", False), ("wide500Nearby", True)):
                        rows[arm] = pack(docs, wide_order(wide, longer, neighbors, fine, order, cap), cap)
                    cases[f"{where}/{cap}"] = dict(views=rows, edge=edge)
                    timings.append(
                        dict(
                            id=q["id"],
                            scope=where,
                            cap=cap,
                            queryMs=qms,
                            rankMs=ranking_ms,
                            flatRenderMs=flat_ms,
                            conditionalAndControlsMs=edge_ms,
                        )
                    )
            results.append(dict(id=q["id"], cases=cases))
        fine.close()
        wide.close()
        store(base / "packets.json.gz", results)
        study.write_once(
            base / "complete.json",
            dict(
                packets=study.filehash(base / "packets.json.gz"),
                queries=len(results),
                indexBuildMs=ms,
                newEmbeddingTexts=enc.inferred,
                timings=timings,
            ),
        )
    print(panel, len(results), "questions sealed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=["A", "B"])
    run(parser.parse_args().panel)
