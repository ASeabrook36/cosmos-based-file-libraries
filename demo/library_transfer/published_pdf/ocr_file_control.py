"""Compare page-level OCR selection with two inexpensive document-level triggers on identical searches."""

from pathlib import Path

import numpy as np

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import ocr_control, ocr_source_effect, prepare, search


def rank(corpus, queries, enc):
    locations, texts = [], []
    for name, pages in corpus.items():
        entries = []
        for i, page in enumerate(pages, 1):
            if page.strip():
                source = search.Source(name, page)
                entries.extend((i, page[s.lo : s.hi]) for s in source.windows(source.root, 500))
        for page, text in entries or list(enumerate(pages, 1)):
            locations.append((name, page))
            texts.append(text)
    index = Hybrid(texts, enc)
    try:
        result = {}
        for key, (q, vec) in queries.items():
            order = np.argsort(-index.scores(q, vec), kind="stable")
            result[key] = [list(x) for x in list(dict.fromkeys(locations[i] for i in order))[:5]]
        return result
    finally:
        index.db.close()


def run():
    folder = ocr_control.OUT
    files = study.read(prepare.OUT / "selection.json")["files"]
    prior_results = {}
    for mode, source in [("raw", prepare.OUT), ("page", folder)]:
        prior_results[mode] = {r["id"]: r for r in study.read(source / "library-discovery.json")["rows"]}
    flags, cols, query_map = {}, {k: {} for k in ("raw", "fileEmpty", "fileSparse", "page")}, {}
    for f in files:
        name = f["name"]
        native = search.read_pages(name)
        repaired = ocr_control.recognize(name)
        sparse = sum(tokens(text.strip()) < 20 for text in native)
        trigger = dict(
            raw=False, fileEmpty=all(not t.strip() for t in native), fileSparse=2 * sparse >= len(native), page=True
        )
        flags[name] = dict(sparse=sparse, pages=len(native), enabled=trigger, genre=f["genre"])
        for k, cond in trigger.items():
            cols[k][name] = repaired if cond else native
        for q in f["questions"]:
            key = study.qc.digest((name + "\0" + q).encode())[:18]
            assert key not in query_map
            query_map[key] = q
    with DenseEncoder(search.CACHE.parent / "mmlong-discovery-ocr.sqlite") as enc:
        queries = {k: (q, enc.encode([q], cache=False)[0]) for k, q in query_map.items()}
        ranks = {name: rank(corpus, queries, enc) for name, corpus in cols.items()}
    for name, expected in prior_results.items():
        assert ranks[name] == {k: r["ranked"]["passage"] for k, r in expected.items()}, name
    reference = prior_results["raw"]
    totals = {}
    for metric, k in (("file", 1), ("allPages", 1), ("allPages", 5)):
        data, docs = {}, {}
        for key, row in reference.items():
            arms = {}
            for name, ranks_by_query in ranks.items():
                v = ocr_source_effect.found({**row, "ranked": {"passage": ranks_by_query[key]}}, "passage", metric, k)
                if v is not None:
                    arms[name] = dict(supported=v, genre=flags[row["document"]]["genre"])
            if arms:
                docs[key] = row["document"]
                data["source", key] = arms
        groups = {}
        for panel in ("all", "A", "B"):
            sel = {key: arms for key, arms in data.items() if panel == "all" or reference[key[1]]["panel"] == panel}
            groups[panel] = dict(
                n=len(sel),
                counts={mode: sum(a[mode]["supported"] for a in sel.values()) for mode in cols},
                pageVs={mode: paired(sel, mode, "page", docs) for mode in cols if mode != "page"},
            )
        totals[f"{metric}@{k}"] = groups
    ops = {k: sum(v["sparse"] for v in flags.values() if v["enabled"][k]) for k in cols}
    target = folder / "file-trigger-control.json"
    study.write_once(
        target,
        dict(
            program=study.filehash(Path(__file__)),
            reference=study.filehash(folder / "paired-source-effect.json"),
            design="Post-hoc source sensitivity. File-empty and at-least-half-sparse document triggers use the same "
            "fewer-than-20-token OCR operation on eligible pages. The full production layout provider was not run.",
            localOCRPages=ops,
            fileControl=flags,
            results=totals,
            ranked=ranks,
        ),
    )
    print(ops, {k: s["all"]["counts"] for k, s in totals.items()})


if __name__ == "__main__":
    run()
