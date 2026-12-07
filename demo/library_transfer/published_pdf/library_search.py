"""Measure file and physical-page discovery across the 28 complete PDFs without supplying the target filename."""

import argparse
import ast
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from . import ocr_control, prepare, search


def run(repaired):
    root = ocr_control.OUT if repaired else prepare.OUT
    method = "ocr" if repaired else "text"
    assert all(len(list((root / p / "openings").glob("*.json.gz"))) == 14 for p in "AB")
    source = prepare.select()
    labels_file = prepare.DATA / "mmlong-samples-v2.json"
    assert prepare.blob(labels_file.read_bytes()) == study.read(prepare.OUT / "selection.json")["annotationBlob"]
    labels = {(r["doc_id"], r["question"]): r for r in study.read(labels_file)}
    readings = {"passage": [], "page": []}
    texts = {"passage": [], "page": []}
    qs = []
    for f in source:
        name = f["name"]
        pages = (ocr_control.recognize if repaired else search.read_pages)(name)
        previous = len(readings["passage"])
        for i, text in enumerate(pages, 1):
            readings["page"].append((name, i))
            texts["page"].append(text)
            if text.strip():
                src = search.Source(name, text)
                for span in src.windows(src.root, 500):
                    readings["passage"].append((name, i))
                    texts["passage"].append(text[span.lo : span.hi])
        if previous == len(readings["passage"]):
            for i, text in enumerate(pages, 1):
                readings["passage"].append((name, i))
                texts["passage"].append(text)
        qs.extend((name, f["panel"], q) for q in f["questions"])
    dest = root / "library-discovery.json"
    cache = search.CACHE.parent / f"mmlong-discovery-{method}.sqlite"
    rows = []
    with DenseEncoder(cache) as enc:
        # Copy only reusable, content- and encoder-version-addressed vectors from the already sealed named-file searches.
        for p in "AB":
            prior = search.CACHE.parent / f"mmlong-vectors-{p}.sqlite"
            enc.cache.execute("ATTACH DATABASE ? AS warm", (str(prior),))
            with enc.cache:
                enc.cache.execute("INSERT OR IGNORE INTO main.vectors SELECT * FROM warm.vectors")
            enc.cache.execute("DETACH DATABASE warm")
        indexes = {k: Hybrid(t, enc) for k, t in texts.items()}
        for name, panel, q in qs:
            vector = enc.encode([q], cache=False)[0]
            target = labels[name, q]
            seen = {}
            timings = {}
            for k, ix in indexes.items():
                start = perf_counter()
                rank = np.argsort(-ix.scores(q, vector), kind="stable")
                ordered = list(dict.fromkeys(readings[k][i] for i in rank))
                timings[k] = 1000 * (perf_counter() - start)
                seen[k] = ordered[:5]
            rows.append(
                dict(
                    document=name,
                    panel=panel,
                    id=study.qc.digest((name + "\0" + q).encode())[:18],
                    answerable=str(target["answer"]).strip().casefold() != "not answerable",
                    refs=ast.literal_eval(target["evidence_pages"]),
                    ranked=seen,
                    milliseconds=timings,
                )
            )
        for ix in indexes.values():
            ix.db.close()
    sums = {}
    for panel in ("A", "B", "all"):
        group = [r for r in rows if r["panel"] == panel or panel == "all"]
        located = [r for r in group if r["answerable"] and r["refs"]]
        result = {}
        for k in readings:
            stats = Counter()
            for r in group:
                for n in (1, 3, 5):
                    result_pages = {page for doc, page in r["ranked"][k][:n] if doc == r["document"]}
                    stats[f"fileAt{n}"] += bool(result_pages)
                    if r["answerable"] and r["refs"]:
                        stats[f"anyPhysicalPageAt{n}"] += bool(result_pages.intersection(r["refs"]))
                        stats[f"allPhysicalPagesAt{n}"] += set(r["refs"]).issubset(result_pages)
            result[k] = dict(stats, medianLocalRankMs=median(r["milliseconds"][k] for r in group))
        sums[panel] = dict(questions=len(group), withReference=len(located), methods=result)
    body = dict(
        selection=study.filehash(prepare.OUT / "selection.json"),
        program=study.filehash(Path(__file__)),
        input=method,
        documents=len(source),
        recordCounts={k: len(v) for k, v in readings.items()},
        summary=sums,
        rows=rows,
    )
    if not dest.exists():
        study.qc.save(dest, body)
    else:
        prior = study.read(dest)
        assert [(r["id"], r["ranked"]) for r in rows] == [
            (r["id"], {k: [tuple(p) for p in v] for k, v in r["ranked"].items()}) for r in prior["rows"]
        ]
    print(method, sums["all"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ocr", action="store_true")
    run(cli.parse_args().ocr)
