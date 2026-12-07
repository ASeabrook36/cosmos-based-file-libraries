"""Install verified source coordinates, then search full libraries and original grants with the frozen reader."""

import argparse
import gzip
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence import reader, search
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from .material import DATA, MIXED, OUT, PANELS, PUBLIC, mixed_pages, public_pages


def sha(value):
    return study.qc.digest(value.encode() if isinstance(value, str) else value)


def freeze():
    files = [*Path(__file__).parent.glob("*.py"), Path(__file__).with_name("protocol.md")]
    files += [
        study.TRIAL / rel
        for rel in (
            "claim_evidence/page.py",
            "claim_evidence/search.py",
            "claim_evidence/reader.py",
            "reader/dense.py",
            "reader/engine.py",
            "reader/encoder_worker.py",
            "paper_tree/nodes.py",
        )
    ]
    # Grading code is separately frozen and is never imported here.
    files = [
        f
        for f in files
        if f.name in ("trial.py", "material.py", "project.py", "protocol.md") or f.parent != Path(__file__).parent
    ]
    fixtures = {p: study.filehash(MIXED / p / "whole-library/sources.json.gz") for p in "AB"}
    fixtures["Public40"] = study.filehash(PUBLIC / "selection.json")
    study.write_once(
        OUT / "freeze.json",
        dict(
            code={str(f.relative_to(study.TRIAL)): study.filehash(f) for f in files},
            library=fixtures,
            methods=list(search.METHODS),
            budgets=list(search.BUDGETS),
        ),
    )


def install(panel):
    folder = OUT / panel
    dest = folder / "sources.json.gz"
    lock = folder / "source-lock.json"
    if lock.exists():
        assert study.read(lock)["sources"] == study.filehash(dest)
        return search.load(dest)
    start = perf_counter()
    pages = public_pages() if panel == "Public40" else mixed_pages(panel)
    assert len({p["document"] for p in pages}) == len(pages)
    counts = Counter()
    origins = Counter()
    skipped = Counter()
    for p in pages:
        for v in p["elements"].values():
            counts[v["kind"]] += 1
            origins[v["origin"]] += 1
        skipped.update(p["skipped"])
    elapsed = perf_counter() - start
    search.store(dest, pages)
    coordinates = [{k: v for k, v in p.items() if k not in ("title", "text")} for p in pages]
    study.write_once(
        lock,
        dict(
            freeze=study.filehash(OUT / "freeze.json"),
            sources=study.filehash(dest),
            parserSeconds=elapsed,
            documents=len(pages),
            elements=counts,
            origins=origins,
            skipped=skipped,
            rows=sum(len(p["rows"]) for p in pages),
            rawBytes=sum(len(p["text"].encode()) for p in pages),
            compressedCoordinateMapBytes=len(gzip.compress(search.encoded(coordinates), mtime=0)),
        ),
    )
    return pages


def verified(pages, packet):
    blocks = []
    rendered = []
    for i, block in enumerate(packet.blocks, 1):
        d = block[0][0]
        p = pages[d]
        assert all(k == d and 0 <= a < b <= len(p["text"]) for k, a, b in block)
        rendered.append(f"[S{i}] {p['title']}\n" + "\n".join(p["text"][a:b] for _, a, b in block))
        blocks.append([[p["document"], a, b] for _, a, b in block])
    content = "\n\n".join(rendered)
    assert rendered == packet.parts and tokens(content) == packet.used
    return dict(blocks=blocks, tokens=packet.used, sha256=sha(content))


def get_openings(ix, encoder, question, number):
    start = perf_counter()
    vec = encoder.encode([question], cache=False)[0]
    vms = (perf_counter() - start) * 1000
    orders = {}
    times = {}
    candidates = {}
    for width, hybrid in ix.flat.items():
        now = perf_counter()
        scores = hybrid.scores(question, vec)
        ranking = np.argsort(-scores, kind="stable").tolist()
        flat, near = f"flat{width}", f"near{width}"
        orders[flat] = ranking
        times[flat] = vms + 1000 * (perf_counter() - now)
        now = perf_counter()
        orders[near] = ix.near(width, ranking, scores)
        times[near] = times[flat] + 1000 * (perf_counter() - now)
    for kind in ("bodyOnly", "governing"):
        now = perf_counter()
        candidates[kind] = ix.lexical(question, kind, orders["flat190"])
        times[kind] = times["flat190"] + 1000 * (perf_counter() - now)
    cases = {}
    rot = number % len(search.METHODS)
    for cap in search.BUDGETS:
        for arm in search.METHODS[rot:] + search.METHODS[:rot]:
            now = perf_counter()
            if arm in orders:
                packet = reader.Packet(ix.pages)
                ix.fill(packet, 190 if arm.endswith("190") else 425, orders[arm], cap)
                prior = times[arm]
            else:
                kind = "governing" if arm == "physical" else arm
                packet = ix.structured(kind, orders["flat190"], candidates[kind], cap, physical=arm == "physical")
                prior = times[kind]
            ms = prior + (perf_counter() - now) * 1000
            assert packet.used <= cap
            seen = verified(ix.pages, packet)
            stats = dict(seedBlocks=0, seedTokens=0, seedKinds=[], contextSeedBlocks=0)
            if arm not in orders:
                # The same frozen selection with no fallback passages yields the exact seed prefix.
                seed = ix.structured(kind, [], candidates[kind], cap, physical=arm == "physical")
                assert seed.blocks == packet.blocks[: len(seed.blocks)]
                stats.update(seedBlocks=len(seed.blocks), seedTokens=seed.used)
                if arm != "physical":
                    for block in seed.blocks:
                        d, a, b = block[-1]
                        starts, records = ix.lookup[d]
                        pos = np.searchsorted(starts, a, side="right") - 1
                        lo, hi, k = records[pos]
                        assert lo <= a < b <= hi
                        stats["seedKinds"].append(ix.pages[d]["elements"][k]["kind"])
                        stats["contextSeedBlocks"] += int(len(block) > 1)
            cases[f"{arm}/{cap}"] = dict(**seen, ms=ms, **stats)
    return dict(cases=cases, vectorMs=vms, rankMs=times, candidates={k: len(v) for k, v in candidates.items()})


def run(panel):
    freeze()
    pages = install(panel)
    folder = OUT / panel
    path = PUBLIC / "neutral.json" if panel == "Public40" else MIXED / panel / "questions.json"
    questions = study.read(path)
    docs = {p["document"]: p for p in pages}
    groups = [("library", [(list(docs), questions)])]
    with DenseEncoder(DATA / f"typed-claim-transfer-{panel}.sqlite") as encoder:
        for mode in ("library", "supplied"):
            if mode == "supplied":
                assert (folder / "library" / "rank-lock.json").exists()
                grants = (
                    {q["id"]: [q["document"]] for q in questions}
                    if panel == "Public40"
                    else study.read(MIXED / panel / "scoped/scope-documents.json")
                )
                by_grant = defaultdict(list)
                for q in questions:
                    by_grant[tuple(sorted(grants[q["id"]]))].append(q)
                groups.append(("supplied", list(by_grant.items())))
            dst = folder / mode
            lock = dst / "rank-lock.json"
            if lock.exists():
                original = study.read(lock)
                assert all(study.filehash(dst / file) == h for file, h in original["archives"].items())
                continue
            stats = []
            hashes = {}
            names, assignments = groups[-1]
            assert names == mode
            for allowed, qs in assignments:
                allowed = set(allowed)
                subset = [p for p in pages if p["document"] in allowed]
                assert {p["document"] for p in subset} == allowed
                ni, nh = encoder.inferred, encoder.warm_hits
                t = perf_counter()
                ix = reader.Index(subset, encoder)
                stats.append(
                    dict(
                        docs=len(subset),
                        questions=len(qs),
                        storage=ix.storage,
                        seconds=perf_counter() - t,
                        encoded=encoder.inferred - ni,
                        cached=encoder.warm_hits - nh,
                    )
                )
                try:
                    for q in qs:
                        filename = sha(q["id"])[:24] + ".json.gz"
                        p = dst / filename
                        if not p.exists():
                            result = get_openings(ix, encoder, q["question"], questions.index(q))
                            search.store(
                                p, dict(id=q["id"], allowed=sorted(allowed) if mode == "supplied" else None, **result)
                            )
                        hashes[filename] = study.filehash(p)
                finally:
                    ix.close()
            study.write_once(
                lock,
                dict(
                    archives=hashes,
                    source=study.filehash(folder / "source-lock.json"),
                    questionSHA=study.filehash(path),
                    indexes=stats,
                ),
            )
            print("Sealed", panel, mode, len(hashes), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    run(cli.parse_args().panel)
