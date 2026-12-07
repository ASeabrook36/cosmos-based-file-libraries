"""Run blind whole-library retrieval and verify which original elements each opening contains."""

import argparse
import bisect
import gzip
import hashlib
import json
import unicodedata
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from . import page, reader, select

METHODS = ("flat190", "near190", "flat425", "near425", "bodyOnly", "governing", "physical")
BUDGETS = (160, 900)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def store(path, value):
    buf = encoded(value)
    if path.is_file():
        assert gzip.decompress(path.read_bytes()) == buf
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".pending")
    tmp.write_bytes(gzip.compress(buf, compresslevel=3, mtime=0))
    tmp.replace(path)


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def element_id(p, k):
    return unicodedata.normalize("NFC", p["title"] + "_" + k)


def sources(base):
    out = []
    for doc in study.read(base / "library.json"):
        blob = gzip.decompress((base / "sources" / (doc["sha256"] + ".json.gz")).read_bytes())
        assert hashlib.sha256(blob).hexdigest() == doc["sha256"]
        original = json.loads(blob)
        assert select.title(original["title"]) == doc["title"]
        out.append(page.build(original))
    return out


def visible(index, packet):
    """Credit printed titles and complete original element intervals in the union of the shown substrings."""
    seen, partial = set(), set()
    by_doc = defaultdict(list)
    verified = []
    for count, block in enumerate(packet.blocks, 1):
        doc = block[0][0]
        p = index.pages[doc]
        assert all(d == doc and 0 <= a < b <= len(p["text"]) for d, a, b in block)
        verified.append(f"[S{count}] {p['title']}\n" + "\n".join(p["text"][a:b] for _, a, b in block))
        seen.add(element_id(p, "title"))
        by_doc[doc].extend((a, b) for _, a, b in block)
    text = "\n\n".join(verified)
    assert verified == packet.parts and tokens(text) == packet.used
    for d, spans in by_doc.items():
        merged = []
        for a, b in sorted(spans):
            if merged and merged[-1][1] >= a:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        starts, elements = index.lookup[d]
        for a, b in merged:
            i = max(0, bisect.bisect_right(starts, a) - 1)
            while i < len(elements) and elements[i][0] < b:
                lo, hi, k = elements[i]
                if lo < b and hi > a:
                    key = element_id(index.pages[d], k)
                    (seen if a <= lo and hi <= b else partial).add(key)
                i += 1
    return dict(
        visible=sorted(seen),
        partial=sorted(partial - seen),
        blocks=packet.blocks,
        sourceTokens=packet.used,
        sourceChars=sum(b - a for block in packet.blocks for _, a, b in block),
        sha256=select.digest(text),
    )


def freeze(base, panel):
    folder = base / "search"
    folder.mkdir(exist_ok=True)
    sources_lock = study.read(select.OUT / "libraries-lock.json")["panels"][panel]
    selection_lock = study.read(select.OUT / "selection-lock.json")["panels"][panel]
    assert sources_lock["library"] == study.filehash(base / "library.json")
    assert selection_lock["files"]["questions.json"] == study.filehash(base / "questions.json")
    paths = [
        Path(__file__),
        Path(reader.__file__),
        Path(page.__file__),
        select.HERE / "protocol.md",
        study.TRIAL / "reader/engine.py",
        study.TRIAL / "reader/dense.py",
        study.TRIAL / "paper_tree/nodes.py",
    ]
    study.write_once(
        folder / "index-lock.json",
        dict(
            library=sources_lock["library"],
            questions=selection_lock["files"]["questions.json"],
            methods=list(METHODS),
            budgets=list(BUDGETS),
            implementation={p.name: study.filehash(p) for p in paths},
        ),
    )
    return folder


def run(panel):
    base = select.OUT / panel
    folder = freeze(base, panel)
    if (folder / "complete.json").is_file():
        done = study.read(folder / "complete.json")
        assert all(study.filehash(folder / (k + ".json.gz")) == h for k, h in done["questions"].items())
        return
    t = perf_counter()
    pages = sources(base)
    parser_seconds = perf_counter() - t
    available = sorted({element_id(p, k) for p in pages for k, e in p["elements"].items() if e["end"] > e["start"]})
    store(folder / "available.json.gz", available)
    original_units = [p["units"] for p in pages]
    map_bytes = len(gzip.compress(encoded(original_units), compresslevel=5, mtime=0))
    with DenseEncoder(select.DATA / f"feverous-{panel}-vectors.sqlite") as encoder:
        start = perf_counter()
        ix = reader.Index(pages, encoder)
        build_seconds = perf_counter() - start
        try:
            hashes = {}
            for n, q in enumerate(study.read(base / "questions.json")):
                uid = q["id"]
                path = folder / (uid + ".json.gz")
                if not path.exists():
                    start = perf_counter()
                    vector = encoder.encode([q["claim"]], cache=False)[0]
                    vector_ms = (perf_counter() - start) * 1000
                    orders, times, lexical = {}, {}, {}
                    for width, hybrid in ix.flat.items():
                        start = perf_counter()
                        scores = hybrid.scores(q["claim"], vector)
                        ranking = np.argsort(-scores, kind="stable").tolist()
                        flat = "flat" + str(width)
                        near = "near" + str(width)
                        orders[flat] = ranking
                        times[flat] = vector_ms + (perf_counter() - start) * 1000
                        start = perf_counter()
                        orders[near] = ix.near(width, ranking, scores)
                        times[near] = times[flat] + (perf_counter() - start) * 1000
                    for kind in ("bodyOnly", "governing"):
                        start = perf_counter()
                        lexical[kind] = ix.lexical(q["claim"], kind, orders["flat190"])
                        times[kind] = times["flat190"] + (perf_counter() - start) * 1000
                    cases = {}
                    rotation = n % len(METHODS)
                    for cap in BUDGETS:
                        views = {}
                        for arm in METHODS[rotation:] + METHODS[:rotation]:
                            start = perf_counter()
                            if arm in orders:
                                packet = reader.Packet(pages)
                                width = 190 if arm.endswith("190") else 425
                                ix.fill(packet, width, orders[arm], cap)
                                prior = times[arm]
                            else:
                                kind = "governing" if arm == "physical" else arm
                                packet = ix.structured(
                                    kind, orders["flat190"], lexical[kind], cap, physical=arm == "physical"
                                )
                                prior = times[kind]
                            ms = prior + (perf_counter() - start) * 1000
                            assert packet.used <= cap
                            views[arm] = dict(**visible(ix, packet), retrievalMs=ms)
                        cases[str(cap)] = views
                    store(path, dict(id=uid, cases=cases))
                hashes[uid] = study.filehash(path)
                if (n + 1) % 16 == 0:
                    print(panel, n + 1, "complete openings", flush=True)
            study.write_once(
                folder / "complete.json",
                dict(
                    questions=hashes,
                    index=ix.storage,
                    indexBuildSeconds=build_seconds,
                    parserSeconds=parser_seconds,
                    storedCompressedUnitMapBytes=map_bytes,
                    available=study.filehash(folder / "available.json.gz"),
                    rawSourceBytes=sum(len(p["text"].encode()) for p in pages),
                    sourceDocuments=len(pages),
                    code=study.filehash(folder / "index-lock.json"),
                ),
            )
        finally:
            ix.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    args = cli.parse_args()
    run(args.panel)
