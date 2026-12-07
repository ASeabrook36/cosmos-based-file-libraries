"""Read fresh questions from both version libraries using the original full-library hybrid index."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.pack import subtract
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.versioned_library import materials, prepare, reader

from . import census, compact

OUT = study.root_for("shared-revision-reading")
HERE = Path(__file__).resolve().parent
CAP = 1900
ARMS = ("flat", "near", "compact", "withoutPointers", "reinvest")


def select():
    panels, hashes = {}, {}
    for domain in prepare.REVISIONS:
        base = prepare.OUT / domain
        qfile = prepare.DATA / domain / "evaluation/evaluation_set.parquet"
        cols = {c.lower(): c for c in pq.ParquetFile(qfile).schema_arrow.names}
        neutral = pq.read_table(qfile, columns=[cols["type"], cols["question"]]).to_pylist()
        used = {
            " ".join(r["question"].casefold().split())
            for name in ("questions.json", "audit-questions.json")
            for r in study.read(base / name)
        }
        by = defaultdict(list)
        for i, row in enumerate(neutral):
            q = row[cols["question"]]
            if prepare.EXCLUDE.search(q) or " ".join(q.casefold().split()) in used:
                continue
            by[row[cols["type"]]].append((prepare.digest("shared-version-proof-v1/" + q), i, q))
        rows = []
        for cat, choices in sorted(by.items()):
            accepted = 0
            for h, pos, q in sorted(choices):
                ident = " ".join(q.casefold().split())
                if ident in used:
                    continue
                rows.append(
                    dict(id=domain[0] + h[:18], question=q, category=cat, evaluationRow=pos, panel="AB"[accepted % 2])
                )
                used.add(ident)
                accepted += 1
                if accepted == 4:
                    break
            assert accepted == 4
        assert len(rows) == 24
        panels[domain] = rows
        hashes[domain] = dict(
            release=study.filehash(qfile),
            documents=study.filehash(base / "documents.json"),
            upstreamPackets=study.filehash(base / "packets-lock.json"),
        )
    study.write_once(
        OUT / "selection.json",
        dict(
            panels=panels,
            hashes=hashes,
            census=study.filehash(census.OUT / "results.json"),
            files={
                f.name: study.filehash(f) for f in [HERE / "reader_protocol.md", HERE / "compact.py", Path(__file__)]
            },
        ),
    )


def make_passages(v):
    assert all(tag == "text" for _, _, _, tag in v["ranges"])
    return [compact.Passage(d, a, b) for d, a, b, _ in v["ranges"]]


def evidence(text, passages, refs, raw):
    assert compact.expand(text) == raw if (text.startswith(compact.LEGEND + "\n\n")) else True
    return dict(
        text=text,
        tokens=tokens(text),
        sha=prepare.digest(text),
        rawSHA256=prepare.digest(raw),
        ranges=[[p.doc, p.start, p.end] for p in passages],
        quotes=refs,
    )


def reinvest(base, flat_tokens, initial, indexes, headers, seen_windows):
    accepted = list(initial)
    seen = defaultdict(list)
    for p in accepted:
        seen[p.doc].append((p.start, p.end))
    current = base
    raw_limit = flat_tokens
    extra = 0
    for d, lo, hi in seen_windows:
        pieces = [(a, b) for a, b in subtract(lo, hi, seen[d]) if indexes[d].text[a:b].strip()]
        if not pieces:
            continue
        extra += 1
        if extra > 8:
            break
        stop = False
        for a, b in pieces:

            def attempt(end):
                proposal = [*accepted, compact.Passage(d, a, end)]
                ordinary, encoded, _, quotes = compact.render(proposal, indexes, headers)
                return evidence(encoded, proposal, quotes, ordinary), tokens(ordinary)

            nxt, raw = attempt(b)
            if nxt["tokens"] > CAP or raw > 4000:
                # Keep the best verified prefix found. The encoded size can jump at whole-quote boundaries.
                lo0, hi0 = a, b
                best = None
                while lo0 + 1 < hi0:
                    mid = (lo0 + hi0) // 2
                    trial, raw_size = attempt(mid)
                    if trial["tokens"] <= CAP and raw_size <= 4000:
                        best = (mid, trial, raw_size)
                        lo0 = mid
                    else:
                        hi0 = mid
                if best is None or not indexes[d].text[a : best[0]].strip():
                    return current
                b, nxt, raw = best
                stop = True
            accepted.append(compact.Passage(d, a, b))
            seen[d].append((a, b))
            current = nxt
            raw_limit = raw
            if stop or CAP - current["tokens"] < 15 or 4000 - raw_limit < 30:
                return current
    return current


def query_only(parts, indexes, headers):
    # Same selection logic, but build all fingerprints of the opened excerpts on the query path.
    local = [compact.SourceIndex(indexes[p.doc].text[p.start : p.end]) for p in parts]
    offset = [compact.Passage(i, 0, len(s.text)) for i, s in enumerate(local)]
    return compact.render(offset, local, [headers[p.doc] for p in parts])


def run(domain):
    select()
    base = prepare.OUT / domain
    dest = OUT / domain
    dest.mkdir(parents=True, exist_ok=True)
    if (dest / "packets.json.gz").exists():
        return
    rows = study.read(OUT / "selection.json")["panels"][domain]
    docs = study.read(base / "documents.json")
    originals = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
    headers = [f"[p{i + 1}] {materials.header(d)}" for i, d in enumerate(docs)]
    t = perf_counter()
    indexes = [compact.SourceIndex(s) for s in originals]
    built = perf_counter() - t
    occupancy = Counter()
    for ix in indexes:
        occupancy.update(ix.storage())
    spans = census.load(base / "coordinates.json.gz")["spans"]
    data = prepare.DATA / domain
    original_index = census.load(data / "index-text.json.gz")["flat"]
    outputs = []
    costs = []
    with DenseEncoder(data / "vector-cache.sqlite") as enc:
        search = Hybrid(original_index, enc)
        try:
            for q in rows:
                start = perf_counter()
                vec = enc.encode([q["question"]], cache=False)[0]
                scores = search.scores(q["question"], vec)
                ranked = np.argsort(-scores, kind="stable").tolist()
                lookup = (perf_counter() - start) * 1000
                start = perf_counter()
                ordered = [spans[j] for j in ranked]
                f = reader.pack(docs, originals, ordered, CAP)
                fms = (perf_counter() - start) * 1000
                start = perf_counter()
                near = reader.pack(docs, originals, reader.nearby(ranked, spans, scores), CAP)
                nms = (perf_counter() - start) * 1000
                parts = make_passages(f)
                nxt = make_passages(near)
                start = perf_counter()
                raw, packed, drop, refs = compact.render(parts, indexes, headers)
                compactms = (perf_counter() - start) * 1000
                assert raw == f["text"] and compact.expand(packed) == raw
                e = evidence(packed, parts, refs, raw)
                t = perf_counter()
                more = reinvest(e, tokens(raw), parts, indexes, headers, ordered) if refs else e
                extrams = (perf_counter() - t) * 1000
                checkparts = [compact.Passage(*r) for r in more["ranges"]]
                assert checkparts[: len(parts)] == parts
                reconstructed = "\n\n".join(
                    headers[p.doc] + "\n" + originals[p.doc][p.start : p.end] for p in checkparts
                )
                assert compact.expand(more["text"]) == reconstructed and more["tokens"] <= CAP
                start = perf_counter()
                online = query_only(parts, indexes, headers)
                onlinems = (perf_counter() - start) * 1000
                assert online[0] == raw and compact.expand(online[1]) == raw
                views = dict(
                    flat=evidence(raw, parts, [], raw),
                    near=evidence(near["text"], nxt, [], near["text"]),
                    compact=e,
                    withoutPointers=evidence(drop, parts, [], raw),
                    reinvest=more,
                )
                outputs.append(dict(id=q["id"], question=q["question"], views=views))
                costs.append(
                    dict(
                        id=q["id"],
                        lookup=lookup,
                        flat=fms,
                        near=nms,
                        compact=compactms,
                        reinvestExtra=extrams,
                        queryOnly=onlinems,
                        queryOnlyTokens=tokens(online[1]),
                        queryOnlySame=online[1] == packed,
                    )
                )
        finally:
            search.db.close()
    raw = gzip.compress(json.dumps(outputs, separators=(",", ":")).encode(), mtime=0)
    (dest / "packets.json.gz").write_bytes(raw)
    study.write_once(
        dest / "costs.json", dict(indexSeconds=built, documents=len(docs), storage=dict(occupancy), rows=costs)
    )
    print(domain, len(outputs), "source packets verified", flush=True)


def score():
    both = []
    groups = {}
    ok = True
    for domain in prepare.REVISIONS:
        dest = OUT / domain
        outputs = census.load(dest / "packets.json.gz")
        costs = study.read(dest / "costs.json")
        rr = []
        for q, c in zip(outputs, costs["rows"], strict=True):
            assert c["id"] == q["id"]
            v = q["views"]
            assert compact.expand(v["compact"]["text"]) == v["flat"]["text"] and all(
                x["tokens"] <= CAP for x in v.values()
            )
            rr.append(
                dict(
                    id=q["id"],
                    saving=1 - v["compact"]["tokens"] / v["flat"]["tokens"],
                    flat=v["flat"]["tokens"],
                    compact=v["compact"]["tokens"],
                    reinvest=v["reinvest"]["tokens"],
                    extraChars=sum(b - a for d, a, b in v["reinvest"]["ranges"][len(v["flat"]["ranges"]) :]),
                    quoteGroups=len(v["compact"]["quotes"]),
                    queryOnlyTokens=c["queryOnlyTokens"],
                    queryOnlySame=c["queryOnlySame"],
                )
            )
        n = len(rr)
        groups[domain] = dict(
            n=n,
            changed=sum(x["saving"] > 0 for x in rr),
            savesFive=sum(x["saving"] >= 0.05 for x in rr),
            meanSource={k: mean(x[k] for x in rr) for k in ("flat", "compact", "reinvest", "queryOnlyTokens")},
            onlineEquivalent=sum(x["queryOnlySame"] for x in rr),
            meanExtraChars=mean(x["extraChars"] for x in rr),
            medianMS={
                k: median(x[k] for x in costs["rows"])
                for k in ("lookup", "flat", "near", "compact", "reinvestExtra", "queryOnly")
            },
            indexSeconds=costs["indexSeconds"],
            storage=costs["storage"],
            cases=rr,
        )
        ok = ok and groups[domain]["savesFive"] >= 0.2 * n
        both.extend(rr)
    savings = 1 - sum(r["compact"] for r in both) / sum(r["flat"] for r in both)
    study.write_once(
        OUT / "source-results.json",
        dict(
            groups=groups,
            pooledSaving=savings,
            nativeGate=ok and savings >= 0.1,
            inputs={d: study.filehash(OUT / d / "packets.json.gz") for d in prepare.REVISIONS},
        ),
    )
    print("Source savings", savings, "gate", ok and savings >= 0.1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("select", "Legal", "Software", "score"))
    mode = cli.parse_args().stage
    if mode == "select":
        select()
    elif mode == "score":
        score()
    else:
        run(mode)
