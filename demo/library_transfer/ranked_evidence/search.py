"""Rerank ordinary and source-composed candidates at the same shortlist size and source budget."""

import argparse
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare, reader
from demo.library_transfer.mixed_reading import sections
from demo.library_transfer.mixed_relationships import search as mixed
from demo.library_transfer.rerank.packets import Reranker

OUT = study.RECORDS / "ranked-evidence"
METHODS = ["flat64", "nearby64", "header64", "paired64", "separate64", "physical64"]
REVISION = Path(__file__).resolve().parent
SCORE_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c440f23af6f7d6e94d2946bac0bee0a"


class ScoreCache:
    def __init__(self, panel):
        self.worker = Reranker()
        self.db = sqlite3.connect(prepare.DATA / f"ranked-evidence-{panel}.sqlite")
        self.db.execute("CREATE TABLE IF NOT EXISTS predictions (key TEXT PRIMARY KEY, logit REAL NOT NULL)")

    def scores(self, question, texts):
        unique = list(dict.fromkeys(texts))
        keys = {text: hashlib.sha256(json.dumps([SCORE_MODEL, question, text]).encode()).hexdigest() for text in unique}
        found = {}
        for t, k in keys.items():
            row = self.db.execute("SELECT logit FROM predictions WHERE key=?", (k,)).fetchone()
            if row:
                found[t] = row[0]
        missing = [t for t in unique if t not in found]
        start = perf_counter()
        if missing:
            logits = self.worker.scores(question, missing)
            assert len(logits) == len(missing)
            with self.db:
                self.db.executemany(
                    "INSERT INTO predictions VALUES (?,?)", ((keys[t], v) for t, v in zip(missing, logits, strict=True))
                )
            found.update(zip(missing, logits, strict=True))
        return found, len(missing), perf_counter() - start

    def close(self):
        self.worker.close()
        self.db.close()


def unique(groups, limit):
    seen = set()
    result = []
    for g in groups:
        group = tuple(g)
        if group and group not in seen:
            seen.add(group)
            result.append(group)
            if len(result) == limit:
                break
    return result


def heading(lib, spans, headings):
    centers = [(r.document, (r.start + r.end) // 2) for r in spans]
    for doc, center in centers:
        for sec in headings.get(doc, ()):
            if sec.start <= center < sec.end:
                text = lib.sources[doc].text
                a = sec.start
                b = text.find("\n", a, sec.end)
                if b < 0:
                    b = sec.end
                if (
                    0 < b - a <= 170
                    and text[a:b].strip()
                    and not any(s.document == doc and s.start <= a and b <= s.end for s in spans)
                ):
                    return (reader.Span(doc, a, b), *spans)
    return spans


def describe(lib, group):
    # Share the feature allowance across source files. Row and table header stay together.
    by = defaultdict(list)
    for s in group:
        by[s.document].append(lib.sources[s.document].text[s.start : s.end])
    limit = 220 // len(by)
    return "\n".join(lib.titles[d] + "\n" + " ".join(" ".join(parts).split()[:limit]) for d, parts in by.items())


def run(panel):
    base = mixed.ROOT / panel
    dest = OUT / panel
    depth = base / "candidate-depth"
    seal = study.read(depth / "seal.json")
    assert seal["rankings"] == study.filehash(depth / "rankings.json.gz")
    with patch.object(prepare, "CACHE", mixed.ROOT / "blobs"):
        lib = mixed.library(base)
    t = perf_counter()
    headings = sections.original_sections(base, lib)
    native_heading_seconds = perf_counter() - t
    related = {lib.parts[i][0].document for pair in lib.edges for i in pair}
    flat_addresses = {tuple(g): i for i, g in enumerate(lib.flat)}
    bydoc = defaultdict(list)
    for group in lib.flat:
        bydoc[group[0].document].append(group)
    study.write_once(
        dest / "freeze.json",
        dict(
            methods=METHODS,
            model=SCORE_MODEL,
            rankings=seal["rankings"],
            implementation={
                p.name: study.filehash(p)
                for p in (
                    Path(__file__),
                    REVISION / "protocol.md",
                    Path(sections.__file__),
                    Path(Reranker.__init__.__code__.co_filename),
                )
            },
            documents=len(lib.sources),
            declaredHeadings=sum(len(x) for x in headings.values()),
        ),
    )
    questions = {r["id"]: r["question"] for r in study.read(base / "questions.json")}
    cache = ScoreCache(panel)
    try:
        processed = {}
        for rank in outcomes.load(depth / "rankings.json.gz"):
            uid = rank["id"]
            file = dest / "questions" / (uid + ".json.gz")
            if file.is_file():
                processed[uid] = study.filehash(file)
                continue
            t = perf_counter()
            methods = {a: [tuple(reader.Span(*s) for s in g) for g in groups] for a, groups in rank["methods"].items()}
            plain = unique(methods["flat"], 64)
            actual = [tuple(heading(lib, g, headings)) for g in methods["flat"]]
            eligible = any(g[0].document in related for g in plain[:10])
            if eligible:
                pairs = unique(methods["linked"], 16)
                solos = unique(methods["independent"], 16)
                physical = []
                for pair in pairs:
                    doc = pair[0].document
                    row = pair[-2] if len(pair) > 2 and pair[-2].document == doc else pair[0]
                    items = bydoc[doc]
                    overlapping = [(i, g) for i, g in enumerate(items) if g[0].start < row.end and row.start < g[0].end]
                    if overlapping:
                        i, _ = max(overlapping, key=lambda v: min(row.end, v[1][0].end) - max(row.start, v[1][0].start))
                        physical.append(tuple(x for x in pair if x.document == doc) + items[i])

                def compose(extra):
                    return unique([*actual[:48], *extra, *actual[48:]], 64)

                options = {"paired64": compose(pairs), "separate64": compose(solos), "physical64": compose(physical)}
            else:
                options = {a: unique(actual, 64) for a in ("paired64", "separate64", "physical64")}
            options.update(flat64=plain, nearby64=plain, header64=unique(actual, 64))
            assert all(len(v) == 64 for v in options.values())
            descriptions = {g: describe(lib, g) for vs in options.values() for g in vs}
            overhead = perf_counter() - t
            found, count, infer_seconds = cache.scores(questions[uid], list(descriptions.values()))
            output = {}
            for arm, groups in options.items():
                order = sorted(groups, key=lambda g: -found[descriptions[g]])
                if arm == "nearby64":
                    neighbors = []
                    values = {g: found[descriptions[g]] for g in order}
                    ordinary_rank = {g: i for i, g in enumerate(methods["flat"])}
                    for g in order:
                        n = flat_addresses[g]
                        neighbors.append(g)
                        others = [
                            lib.flat[j]
                            for j in (n - 1, n + 1)
                            if 0 <= j < len(lib.flat) and lib.flat[j][0].document == g[0].document
                        ]
                        if others:
                            local = min(others, key=lambda k: (-values.get(k, -1e20), ordinary_rank.get(k, 1e9)))
                            neighbors.append(local)
                    order = neighbors
                for cap in (900, 1900):
                    output[f"{arm}/{cap}"] = lib.pack(order, cap)
            file.parent.mkdir(exist_ok=True, parents=True)
            reader.store(
                file,
                dict(
                    id=uid,
                    eligible=eligible,
                    views=output,
                    modelExamples=count,
                    distinctInputPairs=len(set(descriptions.values())),
                    featureSeconds=overhead,
                    modelSeconds=infer_seconds,
                ),
            )
            processed[uid] = study.filehash(file)
            if len(processed) % 8 == 0:
                print(panel, len(processed), "questions", flush=True)
        if not (dest / "complete.json").exists():
            study.write_once(
                dest / "complete.json",
                dict(
                    freeze=study.filehash(dest / "freeze.json"),
                    questions=processed,
                    buildHeadingMapSeconds=native_heading_seconds,
                ),
            )
        else:
            assert study.read(dest / "complete.json")["questions"] == processed
    finally:
        cache.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=["A", "B"])
    run(parser.parse_args().panel)
