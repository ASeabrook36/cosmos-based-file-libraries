"""Re-run the frozen government section readers on original IBM human support searches and evidence intervals."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import doc2dial_neighbors, doc2dial_sections, doc2dial_short, study, techqa_source
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

ROOT = techqa_source.OUT
ARMS = doc2dial_neighbors.ARMS


def freeze():
    lock = study.read(ROOT / "selection-lock.json")
    assert all(study.filehash(ROOT / n) == v for n, v in lock["files"].items())
    programs = [Path(mod.__file__) for mod in (doc2dial_sections, doc2dial_short, reader, techqa_source)] + [
        Path(__file__)
    ]
    study.write_once(
        ROOT / "reader-freeze.json",
        dict(
            selectionSHA256=study.filehash(ROOT / "selection-lock.json"),
            arms=ARMS,
            caps=list(doc2dial_sections.CAPS),
            primary={"scope": "library", "cap": 300},
            code={str(p.relative_to(study.ROOT)): study.filehash(p) for p in programs},
            fixedControl="Identical 125/190 units, crop locator and rendering to the US agency trial.",
        ),
    )


def build(panel):
    freeze()
    d = ROOT / panel
    archive = d / "openings.json.gz"
    if archive.exists():
        assert study.filehash(archive) == study.read(d / "opening-lock.json")["openingsSHA256"]
        return
    docs = {k: (d / "corpus" / k).read_bytes().decode() for k in study.read(d / "files.json")}
    questions = study.read(d / "questions.json")
    rows = []
    with DenseEncoder("/private/tmp/library-techqa-direct.sqlite") as enc:

        def indexes(source):
            return doc2dial_sections.Library(source, enc), doc2dial_short.ShortIndex(source, enc)

        global_ix, global_short = indexes(docs)
        geometry = global_ix.geometry
        try:
            for q in questions:
                original = q["sourceDocument"]
                scoped, scoped_short = indexes({original: docs[original]})
                query = q["question"]
                vec = enc.encode([query], cache=False)[0]
                try:
                    for scope, core, short in [("library", global_ix, global_short), ("file", scoped, scoped_short)]:
                        views = core.query(query, vec)
                        for a, c, packet in short.packets(query, vec):
                            views[a, c] = packet
                        for arm in ARMS:
                            for cap in doc2dial_sections.CAPS:
                                z = views[arm, cap]
                                cards = [core.reader.docs[k].card(reader.Span(k, i, j)) for k, i, j in z["ranges"]]
                                text = "\n\n".join(cards)
                                assert tokens(text) == z["tokens"] <= cap
                                rows.append(
                                    dict(
                                        id=q["id"],
                                        scope=scope,
                                        arm=arm,
                                        cap=cap,
                                        textSHA256=study.qc.digest(text.encode()),
                                        ranges=z["ranges"],
                                        tokens=z["tokens"],
                                    )
                                )
                finally:
                    scoped.close()
                    scoped_short.close()
        finally:
            global_ix.close()
            global_short.close()
    assert len(rows) == 24 * 6 * 3 * 2
    study.write_once(d / "geometry.json", geometry)
    techqa_source.write_binary(archive, gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0))
    study.write_once(
        d / "opening-lock.json",
        dict(
            count=len(rows),
            openingsSHA256=study.filehash(archive),
            readerFreeze=study.filehash(ROOT / "reader-freeze.json"),
            geometrySHA256=study.filehash(d / "geometry.json"),
        ),
    )
    print(panel, len(rows), "frozen openings", flush=True)


def merged(ranges):
    result = []
    for a, b in sorted(ranges):
        if result and a <= result[-1][1]:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def assess(required, shown):
    # Count only original non-whitespace characters and require every full designated word for the primary outcome.
    current = merged(shown)
    all_chars = sum(b - a for a, b, _, _ in required)
    seen_chars = sum(max(0, min(b, j) - max(a, i)) for a, b, _, _ in required for i, j in current)
    assert seen_chars <= all_chars
    return seen_chars == all_chars, seen_chars / all_chars


def score():
    freeze()
    seals = {p: study.read(ROOT / p / "opening-lock.json") for p in "AB"}
    rows = []
    geo = []
    for panel in "AB":
        d = ROOT / panel
        assert seals[panel]["openingsSHA256"] == study.filehash(d / "openings.json.gz")
        openings = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
        docs = {k: (d / "corpus" / k).read_bytes().decode() for k in study.read(d / "files.json")}
        metadata = study.read(d / "files.json")
        keys = {q["id"]: q for q in study.read(d / "proof.json")}
        for fid, m in metadata.items():
            geo.append(
                dict(
                    panel=panel,
                    document=fid,
                    role=m["role"],
                    htmlHeads=m["officialHTMLHeadings"],
                    usedHeads=len(m["verifiedHeadings"]),
                    words=len(docs[fid].split()),
                    tokens=tokens(docs[fid]),
                )
            )
        for r in openings:
            q = keys[r["id"]]
            witness = q["witness"]
            shown = [[i, j] for k, i, j in r["ranges"] if k == q["document"]]
            complete, fraction = assess(witness, shown)
            gold_tokens = tokens(q["gold"]["ANSWER"])
            rows.append(
                dict(
                    panel=panel,
                    id=r["id"],
                    arm=r["arm"],
                    cap=r["cap"],
                    scope=r["scope"],
                    tokens=r["tokens"],
                    complete=complete,
                    fraction=fraction,
                    correctFileFirst=r["ranges"][0][0] == q["document"],
                    correctFileVisible=bool(shown),
                    distinctFiles=len({k for k, _, _ in r["ranges"]}),
                    officialSpanTokens=gold_tokens,
                    targetHasVerifiedHTMLHeading=bool(metadata[q["document"]]["verifiedHeadings"]),
                )
            )
    cohorts = defaultdict(list)
    for r in rows:
        for group in (r["panel"], "all"):
            for subset in ("all", "answer-size" if r["officialSpanTokens"] <= r["cap"] else "oversize"):
                cohorts[group, r["scope"], r["cap"], subset].append(r)
    summary = []
    for (group, scope, cap, subset), items in sorted(cohorts.items()):
        by = defaultdict(dict)
        for r in items:
            by[r["arm"]][r["id"]] = r
        baseline = by["wholeSection"]
        ids = sorted(baseline)
        rs = {}
        for arm, v in by.items():
            assert set(v) == set(ids)
            deltas = np.array([int(baseline[i]["complete"]) - int(v[i]["complete"]) for i in ids])
            rng = np.random.default_rng(6172026)
            subsets = defaultdict(list)
            for idx, i in enumerate(ids):
                subsets[v[i]["panel"]].append(idx)
            sims = sum(deltas[rng.choice(a, (10000, len(a)))].sum(axis=1) for a in subsets.values()) / len(ids)
            rs[arm] = dict(
                n=len(ids),
                complete=sum(r["complete"] for r in v.values()),
                atLeastHalf=sum(r["fraction"] >= 0.5 for r in v.values()),
                meanCoverage=mean(r["fraction"] for r in v.values()),
                meanTokens=mean(r["tokens"] for r in v.values()),
                firstCorrect=sum(r["correctFileFirst"] for r in v.values()),
                anyCorrect=sum(r["correctFileVisible"] for r in v.values()),
                avgDistinctFiles=mean(r["distinctFiles"] for r in v.values()),
                sectionOnly=int((deltas == 1).sum()),
                controlOnly=int((deltas == -1).sum()),
                sectionDeltaPP=float(100 * deltas.mean()),
                pairedSource95PP=(100 * np.quantile(sims, [0.025, 0.975])).tolist(),
            )
        summary.append(
            dict(
                cohort=group,
                scope=scope,
                cap=cap,
                subset=subset,
                medianGoldTokens=median(r["officialSpanTokens"] for r in baseline.values()),
                arms=rs,
            )
        )
    study.write_once(
        ROOT / "source-results.json",
        dict(
            selection=study.filehash(ROOT / "selection-lock.json"),
            readers=study.filehash(ROOT / "reader-freeze.json"),
            openingSeals=seals,
            method="Official source interval, allowing whitespace gaps. Complete requires every original nonblank "
            "character in the designated revision. Ten thousand paired source bootstrap draws within official "
            "release split. The answer-size subset considers only literal answer tokens and ignores citation "
            "overhead. All selected questions are primary.",
            geometry=geo,
            summary=summary,
            rows=rows,
        ),
    )
    for z in summary:
        if z["scope"] == "library" and z["subset"] == "all":
            print(z["cohort"], z["cap"], {k: v["complete"] for k, v in z["arms"].items()}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["freeze", "A", "B", "score"])
    a = p.parse_args().action
    if a == "freeze":
        freeze()
    elif a == "score":
        score()
    else:
        build(a)
