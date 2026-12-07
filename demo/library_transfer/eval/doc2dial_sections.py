"""Test authored section search on independently held-out government guidance at two scopes and three budgets."""

import argparse
import bisect
import gzip
import json
import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import doc2dial_transfer as fixture
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

OUT = fixture.OUT
ARMS = ("fixed500", "near500", "direct5000", "artificial", "wholeSection")
SCOPES = ("library", "file")
CAPS = (900, 300, 5500)


def cuts(doc, authored):
    starts = [m.start() for m in re.finditer(r"\S+", doc.text)]
    counts = [bisect.bisect_left(starts, s.hi) - bisect.bisect_left(starts, s.lo) for s in authored]
    assert all(counts) and sum(counts) == len(starts)
    shift = list(counts)
    rng = random.Random(study.qc.digest(("length-placebo/v1/" + doc.text).encode()))
    rng.shuffle(shift)
    if shift == counts and len(set(counts)) > 1:
        shift = counts[1:] + counts[:1]
    indices = [0]
    k = 0
    for n in shift[:-1]:
        k += n
        indices.append(starts[k])
    indices.append(len(doc.text))
    result = [reader.Span(doc.name, a, b) for a, b in zip(indices, indices[1:], strict=False)]
    assert sorted(counts) == sorted(len(doc.text[s.lo : s.hi].split()) for s in result)
    return result


class Library:
    def __init__(self, docs, encoder):
        self.reader = lib = reader.Library.__new__(reader.Library)
        lib.docs = {k: reader.Source(k, v) for k, v in docs.items()}
        lib.units = {k: [] for k in ("fixed500", "direct5000", "wholeSection", "artificial")}
        self.geometry = []
        for name, d in lib.docs.items():
            sections = [s for s in d.sections if d.text[s.lo : s.hi].strip()]
            # Whitespace preceding the first authored heading remains in both source partitions.
            sections[0] = reader.Span(name, 0, sections[0].hi)
            placebo = cuts(d, sections)
            lib.units["fixed500"].extend(d.windows(d.root, 500))
            lib.units["direct5000"].extend(d.windows(d.root, 5000))
            lib.units["wholeSection"].extend(sections)
            lib.units["artificial"].extend(placebo)
            genuine = {s.lo for s in sections[1:]}
            artificial = {s.lo for s in placebo[1:]}
            self.geometry.append(
                dict(
                    document=name,
                    sections=len(sections),
                    interior=len(genuine),
                    coincident=len(genuine & artificial),
                    authoredTokens=[tokens(d.text[s.lo : s.hi]) for s in sections],
                    artificialTokens=[tokens(d.text[s.lo : s.hi]) for s in placebo],
                )
            )
        lib.indexes = {
            arm: Hybrid([s.doc + "\n" + docs[s.doc][s.lo : s.hi] for s in units], encoder)
            for arm, units in lib.units.items()
        }

    def query(self, query, vec):
        lib = self.reader
        rr = {}
        scores = {}
        clock = {}
        for arm, idx in lib.indexes.items():
            t = perf_counter()
            scores[arm] = idx.scores(query, vec)
            rr[arm] = np.argsort(-scores[arm], kind="stable").tolist()
            clock[arm] = 1000 * (perf_counter() - t)
        fine = defaultdict(list)
        for i in rr["fixed500"]:
            s = lib.units["fixed500"][i]
            fine[s.doc].append(s)
        return {(arm, cap): lib.packet(arm, cap, rr, scores, fine, clock) for arm in ARMS for cap in CAPS}

    def close(self):
        self.reader.close()


def freeze_protocol():
    selection = study.read(OUT / "selection-lock.json")
    for f, h in selection["files"].items():
        assert study.filehash(OUT / f) == h
    study.write_once(
        OUT / "source-protocol.json",
        dict(
            selectionSHA256=study.filehash(OUT / "selection-lock.json"),
            armOrder=list(ARMS),
            scopeOrder=list(SCOPES),
            capOrder=list(CAPS),
            implementation=study.filehash(Path(__file__)),
            commonPacker=study.filehash(Path(reader.__file__)),
            criterion="Disclosure is complete when every published response supporting span is visible in original "
            "source coordinates. Also check the union with the user's original condition spans. Primary outcome never "
            "uses the reference answer text to accept a search packet.",
            placebo="Preserve section count and the exact distribution of nonwhitespace word counts per document. "
            "Shuffle those lengths by source hash before retrieval. Split at word boundaries, on the same "
            "original marked-up source. Titles and all original characters are accessible to every method.",
            selection="On panel A, rank route/cap pairs by the minimum net gain over all four comparison arms; "
            "eligible if at least 2 additional questions over every comparator, including the boundary placebo. "
            "Ties favor whole library and 900, 300, then 5500. Freeze this selection before scoring B. Confirm if the "
            "nominated option beats all four controls on B and has at least five percentage points pooled gain over "
            "the best control across both panels. Queue native answering only on confirmation. Report all trials.",
            costs="Caps include complete first source text plus ordinary range citations; no users are assigned or "
            "asked to seek government advice. The model-facing question, file restriction, ranker and packing are "
            "identical except for the retrieval units.",
        ),
    )


def build(panel):
    freeze_protocol()
    dest = OUT / panel
    path = dest / "openings.json.gz"
    if path.exists():
        assert study.filehash(path) == study.read(dest / "opening-lock.json")["sha256"]
        return
    docs = {name: (dest / "corpus" / name).read_text() for name in study.read(dest / "files.json")}
    questions = sorted(study.read(dest / "gold.json"), key=lambda q: q["id"])
    output = []
    geo = []
    with DenseEncoder("/private/tmp/library-gov-section-transfer.sqlite") as enc:
        global_index = Library(docs, enc)
        try:
            geo = global_index.geometry
            for q in questions:
                query = q["question"]
                vec = enc.encode([query], cache=False)[0]
                name = q["sourceDocument"]
                scoped = Library({name: docs[name]}, enc)
                try:
                    for scope, lib in [("library", global_index), ("file", scoped)]:
                        for (arm, cap), v in lib.query(query, vec).items():
                            cards = [global_index.reader.docs[d].card(reader.Span(d, a, b)) for d, a, b in v["ranges"]]
                            text = "\n\n".join(cards)
                            assert tokens(text) == v["tokens"] <= cap
                            output.append(
                                dict(
                                    id=q["id"],
                                    scope=scope,
                                    arm=arm,
                                    cap=cap,
                                    tokens=v["tokens"],
                                    ranges=v["ranges"],
                                    choices=v["choices"],
                                    textSHA256=study.qc.digest(text.encode()),
                                )
                            )
                finally:
                    scoped.close()
        finally:
            global_index.close()
    blob = gzip.compress(json.dumps(output, separators=(",", ":")).encode(), mtime=0)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(blob)
    temp.replace(path)
    study.write_once(dest / "geometry.json", geo)
    study.write_once(
        dest / "opening-lock.json",
        dict(
            sha256=study.filehash(path),
            protocolSHA256=study.filehash(OUT / "source-protocol.json"),
            geometrySHA256=study.filehash(dest / "geometry.json"),
            activities=len(output),
        ),
    )
    print(panel, "sealed", len(output), "actual openings", flush=True)


def contains(required, shown):
    intervals = sorted(shown)
    for lo, hi, _, _ in required:
        end = lo
        for a, b in intervals:
            if a <= end:
                end = max(end, b)
        if end < hi:
            return False
    return True


def score(panel):
    if panel == "B":
        assert (OUT / "nomination.json").exists()
    dest = OUT / panel
    lock = study.read(dest / "opening-lock.json")
    archive = dest / "openings.json.gz"
    assert (
        study.filehash(archive) == lock["sha256"]
        and study.filehash(OUT / "source-protocol.json") == lock["protocolSHA256"]
    )
    keys = {p["id"]: p for p in study.read(dest / "proof.json")}
    by = defaultdict(list)
    scored = []
    for row in json.loads(gzip.decompress(archive.read_bytes())):
        p = keys[row["id"]]
        shown = [(a, b) for doc, a, b in row["ranges"] if doc == p["document"]]
        r = dict(
            id=p["id"],
            document=p["document"],
            scope=row["scope"],
            cap=row["cap"],
            arm=row["arm"],
            tokens=row["tokens"],
            solution=contains(p["solution"], shown),
            solutionAndCondition=contains(p["solution"] + p["condition"], shown),
            originPresent=bool(shown),
        )
        by[r["scope"], r["cap"], r["arm"]].append(r)
        scored.append(r)
    summary = []
    for (scope, cap, arm), rs in sorted(by.items()):
        summary.append(
            dict(
                scope=scope,
                cap=cap,
                arm=arm,
                n=len(rs),
                solution=sum(r["solution"] for r in rs),
                solutionAndCondition=sum(r["solutionAndCondition"] for r in rs),
                originPresent=sum(r["originPresent"] for r in rs),
                meanTokens=mean(r["tokens"] for r in rs),
            )
        )
    study.write_once(dest / "source-results.json", dict(openingsSHA256=lock["sha256"], summaries=summary, rows=scored))
    print(panel, [(s["scope"], s["cap"], s["arm"], s["solution"]) for s in summary], flush=True)


def candidates(panel):
    res = study.read(OUT / panel / "source-results.json")
    s = {(r["scope"], r["cap"], r["arm"]): r for r in res["summaries"]}
    return [
        dict(
            scope=scope,
            cap=cap,
            n=s[scope, cap, ARMS[-1]]["n"],
            gains={a: s[scope, cap, ARMS[-1]]["solution"] - s[scope, cap, a]["solution"] for a in ARMS[:-1]},
        )
        for scope in SCOPES
        for cap in CAPS
    ]


def nominate():
    a = candidates("A")
    ranked = sorted(a, key=lambda r: -min(r["gains"].values()))
    chosen = ranked[0] if min(ranked[0]["gains"].values()) >= 2 else None
    study.write_once(
        OUT / "nomination.json", dict(A=study.filehash(OUT / "A/source-results.json"), options=a, selected=chosen)
    )
    print("Nominated", chosen, flush=True)


def confirm():
    nomination = study.read(OUT / "nomination.json")
    a = nomination["selected"]
    bs = candidates("B")
    b = next((r for r in bs if a and (r["scope"], r["cap"]) == (a["scope"], a["cap"])), None)
    confirmed = bool(
        a
        and min(b["gains"].values()) > 0
        and min((a["gains"][k] + b["gains"][k]) / (a["n"] + b["n"]) for k in ARMS[:-1]) >= 0.05
    )
    geometry = [r for panel in fixture.PANELS for r in study.read(OUT / panel / "geometry.json")]
    sizes = {k: [n for r in geometry for n in r[k]] for k in ["authoredTokens", "artificialTokens"]}
    out = dict(
        nominationSHA256=study.filehash(OUT / "nomination.json"),
        B=study.filehash(OUT / "B/source-results.json"),
        independentlyConfirmed=confirmed,
        selectedB=b,
        allB=bs,
        sectionGeometry={k: dict(n=len(ns), medianTokens=median(ns), meanTokens=mean(ns)) for k, ns in sizes.items()},
        coincidentInteriorBoundaries=sum(r["coincident"] for r in geometry),
        interiorBoundaries=sum(r["interior"] for r in geometry),
    )
    study.write_once(OUT / "confirmation.json", out)
    print("Confirmed", confirmed, b, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["run", "build", "score"])
    cli.add_argument("panel", nargs="?", choices=fixture.PANELS)
    a = cli.parse_args()
    if a.action == "run":
        build("A")
        score("A")
        nominate()
        build("B")
        score("B")
        confirm()
    elif a.action == "build":
        build(a.panel)
    else:
        score(a.panel)
