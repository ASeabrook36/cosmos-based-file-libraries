"""Pool existing passage expansion postings into source section profiles with matched boundary controls."""

import argparse
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.rerank.packets import flat_groups
from demo.library_transfer.sparse_intake import trial

from .field import CACHE, HERE, MODEL, OUT, PANELS, ScopedHybrid, Sources, SparseIndex, ranked
from .ingest import binary_root, cache_path


def physical_sections(src):
    keys = defaultdict(list)
    groups = defaultdict(list)
    actual = np.zeros(len(src.flat), dtype=np.int32)
    for i, u in enumerate(src.flat):
        keys[u.doc].append(i)
        a = src.atoms[u.keys[len(u.keys) // 2]]
        if any(p.casefold() != src.titles[u.doc].casefold() for p in a.path):
            groups[u.doc, a.section].append(i)
    c = 0
    for member in groups.values():
        if len(member) > 1:
            c += 1
            actual[member] = c
    rotated = actual.copy()
    for ids in keys.values():
        rotated[ids] = np.roll(actual[ids], len(ids) // 2)
    assert np.array_equal(np.bincount(actual), np.bincount(rotated))
    return actual, rotated


def compile_profiles(index, codes):
    counts = np.bincount(codes)
    terms = [[] for _ in counts]
    for j, t in enumerate(index.terms):
        a, b = index.offsets[j : j + 2]
        weights = np.bincount(codes[index.rows[a:b]], weights=index.weights[a:b], minlength=len(counts))
        for group in np.flatnonzero(weights[1:]) + 1:
            terms[group].append((weights[group] / counts[group], int(t)))
    rows = []
    for entries in terms:
        pairs = sorted(entries, key=lambda row: (-row[0], row[1]))[:128]
        rows.append(([v for w, v in pairs], [w for w, v in pairs]))
    return SparseIndex.encode(rows)


def prefix(order, code, profile):
    eligible = {}
    for index in order[:24]:
        group = code[index]
        if group and group != code[order[0]] and group not in eligible:
            eligible[group] = index
    groups = (
        list(eligible)
        if profile is None
        else sorted((g for g in eligible if profile[g] > 0), key=lambda g: -profile[g])
    )
    return list(dict.fromkeys([order[0], *(eligible[g] for g in groups[:2]), *order]))


def run(panel):
    base = OUT / panel
    out = base / "section-profiles"
    out.mkdir(exist_ok=True)
    dep = [
        HERE / "section-supplement.md",
        Path(__file__),
        base / "word-ablation" / "rank-lock.json",
        base / "rank-lock.json",
    ]
    study.write_once(out / "freeze.json", {str(p.relative_to(study.ROOT)): study.filehash(p) for p in dep})
    source = Sources(study.RECORDS / PANELS[panel] / "corpus")
    assert source.digests == study.read(base / "source-lock.json")["documents"]
    root = binary_root(panel)
    binary = root / "section-profiles"
    binary.mkdir(exist_ok=True)
    text_root = root / "word-ablation"
    if not (text_root / "printed.npz").is_file():
        text_root = root
    assert (
        study.filehash(text_root / "printed.npz")
        == study.read(base / "word-ablation" / "field-lock.json")["printed"]["sha256"]
    )
    plain = SparseIndex.read(root / "plain.npz")
    printed = SparseIndex.read(text_root / "printed.npz")
    actual, wrong = physical_sections(source)
    measures = {}
    profiles = {}
    for name, index, code in [
        ("sectionLearned", plain, actual),
        ("sectionPrinted", printed, actual),
        ("shiftedSections", plain, wrong),
    ]:
        start = perf_counter()
        profiles[name] = compile_profiles(index, code)
        duration = perf_counter() - start
        f = binary / (name + ".npz")
        profiles[name].write(f)
        measures[name] = dict(
            buildSeconds=duration,
            postings=len(profiles[name].rows),
            indexBytes=f.stat().st_size,
            membershipBytes=code.nbytes,
            sections=profiles[name].n - 1,
            applicablePassages=int(np.count_nonzero(code)),
            sha256=study.filehash(f),
        )
    if not (out / "installation.json").exists():
        study.qc.save(out / "installation.json", measures)
    else:
        assert all(study.read(out / "installation.json")[k]["sha256"] == x["sha256"] for k, x in measures.items())
    texts, _ = trial.inputs(source)
    worker = trial.Worker(MODEL, cache_path(panel))
    result = []
    new_views = {}
    snapshot = load(base / "packets.json.gz")
    times = []
    try:
        worker.run("query", ["initialize tokenizer"])
        key = {"U1": "u1", "U2": "u2"}.get(panel, panel)
        with DenseEncoder(CACHE / ("depth-" + key + ".sqlite")) as enc:
            idx = ScopedHybrid(texts, [u.doc for u in source.flat], enc)
            try:
                for q in study.read(base / "questions-and-views.json"):
                    question = q["question"]
                    token = worker.run("query", [question])[0]
                    v = enc.encode([question], cache=False)[0]
                    sparse = plain.score(token)
                    ps = {}
                    ms = {}
                    for name, profile in profiles.items():
                        t = perf_counter()
                        ps[name] = profile.score(token)
                        ms[name] = (perf_counter() - t) * 1000
                    item = {**q, "arms": {}}
                    for scope, doc in (("library", None), ("activeFile", q["file"])):
                        ix, hyb = idx.scores(question, v, doc)
                        scores = 0.55 * trial.rerank_scores(sparse[ix]) + 0.45 * trial.rerank_scores(hyb)
                        order = ix[ranked(scores)[:40]]
                        item["arms"][scope] = {}
                        for name in ("plainFusion", "sectionDiversity", *profiles):
                            t = perf_counter()
                            new = (
                                order
                                if name == "plainFusion"
                                else prefix(order, wrong if name == "shiftedSections" else actual, ps.get(name))
                            )
                            delta = (perf_counter() - t) * 1000 + ms.get(name, 0)
                            for near in (False, True):
                                m = name + ("Near" if near else "")
                                view = source._pack(flat_groups(source, new, near), 900)
                                h = study.qc.digest(view["text"].encode())
                                if name == "plainFusion":
                                    assert h == q["arms"][scope][m] and view == snapshot[h]
                                if h not in snapshot:
                                    new_views[h] = view
                                item["arms"][scope][m] = h
                                times.append(dict(id=q["id"], scope=scope, method=m, extraRetrievalMs=delta))
                    result.append(item)
            finally:
                idx.close()
    finally:
        worker.close()
    store(out / "additional-packets.json.gz", new_views)
    study.write_once(out / "questions-and-views.json", result)
    if not (out / "timing.json").exists():
        study.qc.save(out / "timing.json", times)
    study.write_once(
        out / "rank-lock.json",
        {
            k: study.filehash(out / k)
            for k in (
                "additional-packets.json.gz",
                "questions-and-views.json",
                "installation.json",
                "freeze.json",
                "timing.json",
            )
        },
    )
    print(panel, "complete section-profile rankings", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    run(p.parse_args().panel)
