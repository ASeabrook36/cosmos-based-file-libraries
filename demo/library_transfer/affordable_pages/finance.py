"""Replay the full FinanceBench rank lists under fixed physical-page and ordinary reading budgets."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import sleep
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import prepare, score, search

from . import reader

OUT = study.RECORDS / "affordable-pages/finance"
METRICS = ("meanOfficialPhraseRecall", "allPages", "pageRecall", "allExactOfficialText", "tokens", "renderMS")


class Coordinates:
    def __init__(self, coords):
        self.raw = coords

    def __len__(self):
        return len(self.raw)

    def __getitem__(self, i):
        d, p, a, b = map(int, self.raw[i])
        return (d, p), a, b


def archive(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def src_seal(kind, width):
    return prepare.OUT / f"{kind}-search-{width}.json"


def capture(kind, width):
    original = src_seal(kind, width)
    baseline = study.read(original)
    qs = study.read(prepare.OUT / "questions.json")
    assert len(qs) == 150 and {q["id"] for q in qs} == set(baseline["receipts"])
    dest = OUT / kind / str(width)
    dest.mkdir(parents=True, exist_ok=True)
    folder = prepare.TEMP / f"{kind}-rank-v2-{width}"
    db = search.Search(width, True)
    coords = Coordinates(db.coords)
    doc_ids = db.coords[:, 0]
    try:
        packet_hash = {}
        mismatches = []
        for number, q in enumerate(qs):
            uid = q["id"]
            old = folder / (uid + ".json.gz")
            rank = folder / (uid + ".npy")
            assert study.filehash(old) == baseline["receipts"][uid]
            old_data = archive(old)
            path = dest / (uid + ".json.gz")
            if not path.exists():
                order = np.load(rank, allow_pickle=False)
                assert len(order) == len(coords)
                inverse = reader.positions(order)
                assert int(inverse[order[0]]) == 0
                top = list(map(int, db.coords[int(order[0]), :2]))
                assert old_data["views"]["flat"]["top"] == top
                views = {}
                for budget in reader.BUDGETS:
                    views[str(budget)] = {}
                    for method in reader.ARMS:
                        v = reader.render(db.page_view, coords, order, doc_ids, budget, method, inverse=inverse)
                        v["top"] = top
                        views[str(budget)][method] = v
                    if not views[str(budget)]["whole"]["expanded"]:
                        assert views[str(budget)]["whole"]["blocks"] == views[str(budget)]["near"]["blocks"]
                wire = dict(id=uid, rankSHA256=study.filehash(rank), original900=baseline["receipts"][uid], views=views)
                search.dump(path, wire)
            z = archive(path)
            assert z["rankSHA256"] == study.filehash(rank) and z["original900"] == baseline["receipts"][uid]
            for a in ("flat", "near"):
                a_900 = z["views"]["900"][a]
                old_view = old_data["views"][a]
                if any(a_900[k] != old_view[k] for k in ("blocks", "tokens", "top")):
                    mismatches.append(
                        dict(
                            id=uid,
                            arm=a,
                            oldBlocks=old_view["blocks"],
                            newBlocks=a_900["blocks"],
                            oldTokens=old_view["tokens"],
                            newTokens=a_900["tokens"],
                        )
                    )
            packet_hash[uid] = study.filehash(path)
            if number % 25 == 24:
                print(kind, width, "captured", number + 1, flush=True)
    finally:
        db.db.close()
    result = dict(
        questions=150,
        packets=packet_hash,
        control900Overrides=mismatches,
        sourceRankSeal=study.filehash(original),
        sourceQuestionSHA256=study.filehash(prepare.OUT / "questions.json"),
        sourceManifestSHA256=study.filehash(prepare.OUT / "documents.json"),
        originals=study.filehash(prepare.OUT / "source-audit.json"),
        renderer=study.filehash(Path(reader.__file__)),
        implementation=study.filehash(Path(__file__)),
        protocol=study.filehash(Path(reader.__file__).with_name("protocol.md")),
    )
    study.write_once(dest / "complete.json", result)


def paired(rows, metric):
    by = defaultdict(list)
    for r in rows:
        vals = [r["methods"][a][metric] for a in reader.ARMS]
        if all(v is not None for v in vals):
            by[r["cluster"]].append(vals)
    vals = list(by.values())
    sums = np.array([np.sum(z, axis=0) for z in vals])
    ns = np.array([len(z) for z in vals])
    rng = np.random.default_rng(511431)
    draws = rng.integers(len(vals), size=(6000, len(vals)))
    sampled = sums[draws].sum(axis=1) / ns[draws].sum(axis=1)[:, None]
    obs = sums.sum(axis=0) / ns.sum()
    strongest = np.argmax(obs[:2])
    delta = 100 * (obs[2] - max(obs[:2]))
    diff = 100 * (sampled[:, 2] - sampled[:, :2].max(axis=1))
    by_method = {}
    for a in (0, 1):
        margins = [float(v[2]) - float(v[a]) for group in vals for v in group]
        by_method[reader.ARMS[a]] = dict(
            gains=sum(x > 0 for x in margins), losses=sum(x < 0 for x in margins), ties=sum(x == 0 for x in margins)
        )
    intervals = np.quantile(diff, [0.025, 0.975])
    return dict(
        n=int(ns.sum()),
        distinctSourceClusters=len(vals),
        strongest=reader.ARMS[strongest],
        deltaPP=float(delta),
        cluster95PP=list(map(float, intervals)),
        pairedCounts=by_method,
    )


def evaluate(kind, width):
    base = OUT / kind / str(width)
    seal = study.read(base / "complete.json")
    docs = study.read(prepare.OUT / "documents.json")
    by_id = {d["id"]: d for d in docs}
    pages = search.PageView(docs)
    source = SimpleNamespace(docs=docs, page_view=pages)
    cohorts = {v["id"]: v for v in study.read(prepare.OUT / "eval-cohorts.json")}
    release = {r["financebench_id"]: r for r in prepare.read_lines(prepare.QUEST)}
    detailed = {str(b): [] for b in reader.BUDGETS}
    for uid, h in seal["packets"].items():
        path = base / (uid + ".json.gz")
        assert study.filehash(path) == h
        body = archive(path)
        c = cohorts[uid]
        original = release[uid]
        labels = score.evidence(original, by_id)
        group = by_id[c["declaredFile"]]["gitBlob"]
        for b in reader.BUDGETS:
            r = dict(id=uid, panel=c["panel"], kind=c["kind"], cluster=group, methods={})
            for a in reader.ARMS:
                v = body["views"][str(b)][a]
                with patch.object(score, "CAP", b):
                    metrics = score.evaluate(v, labels, source)
                metrics["expanded"] = v["expanded"]
                r["methods"][a] = metrics
            detailed[str(b)].append(r)
    summary = {}
    for b, allrows in detailed.items():
        summary[b] = {}
        for name, rs in (
            ("all", allrows),
            ("A", [r for r in allrows if r["panel"] == "A"]),
            ("B", [r for r in allrows if r["panel"] == "B"]),
        ):
            methods = {}
            for a in reader.ARMS:
                items = [r["methods"][a] for r in rs]
                methods[a] = {k: mean(v[k] for v in items if v[k] is not None) for k in METRICS}
                methods[a].update(
                    allPagesCount=sum(v["allPages"] for v in items),
                    allExactCount=sum(v["allExactOfficialText"] for v in items),
                    wholeCount=sum(v["expanded"] for v in items),
                    medianRenderMS=median(v["renderMS"] for v in items),
                )
            contrasts = {
                m: paired(rs, m) for m in ("meanOfficialPhraseRecall", "allPages", "pageRecall", "allExactOfficialText")
            }
            p = contrasts["meanOfficialPhraseRecall"]
            summary[b][name] = dict(
                n=len(rs),
                methods=methods,
                vsReselectedBest=contrasts,
                meetsWithinCorpusGate=p["deltaPP"] >= 5
                and p["cluster95PP"][0] > 0
                and contrasts["allPages"]["deltaPP"] >= 0,
            )
    study.write_once(
        base / "results.json",
        dict(
            indexKind=kind,
            width=width,
            primaryWidth=width == 190,
            groups=summary,
            sourceSeal=study.filehash(base / "complete.json"),
            perQuestion=detailed,
            comparator900Mismatches=len(seal["control900Overrides"]),
            scoring=(
                "Released original-page four-word phrase recall and physical page coverage. Cluster by original "
                "PDF revision named by the question author, preserve all repeated questions, and select the stronger "
                "ordinary control separately inside every resample."
            ),
            publishedQuestions=study.filehash(prepare.QUEST),
        ),
    )
    print(
        kind,
        width,
        [
            (b, round(summary[str(b)]["all"]["vsReselectedBest"]["meanOfficialPhraseRecall"]["deltaPP"], 2))
            for b in reader.BUDGETS
        ],
        flush=True,
    )


def run(kind, wait):
    required = [src_seal(kind, w) for w in (190, 425)]
    while any(not p.is_file() for p in required):
        if not wait:
            raise ValueError("Waiting on the two independently sealed source rank manifests")
        sleep(25)
    originals = study.read(prepare.OUT / "source-audit.json")
    assert all(
        study.filehash(prepare.TEMP / "pages" / (r["blob"] + ".json.gz")) == r["projection"]
        for r in originals["originals"]
    )
    for width in (190, 425):
        capture(kind, width)
        evaluate(kind, width)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=("bm25", "hybrid"))
    p.add_argument("--wait", action="store_true")
    a = p.parse_args()
    run(a.kind, a.wait)
