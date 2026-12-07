"""Freeze complete text ranks and original passage addresses with the same OCR and local hybrid encoder."""

import argparse
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Source
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.published_pdf import prepare as pdf
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from .prepare import OUT

UNIVERSES = {"scan": ("scan",), "pdf": ("pdf",), "mixed": ("pdf", "scan")}


def inputs(universe):
    pages, questions, texts = [], [], {}
    for collection in UNIVERSES[universe]:
        root = OUT / collection
        checked = study.read(root / "ready.json")
        assert all(study.filehash(root / k) == v for k, v in checked.items())
        pages.extend(study.read(root / "pages.json"))
        questions.extend(study.read(root / "questions.json"))
        texts.update(load(root / "texts.json.gz"))
    assert len(texts) == len(pages) == len({r["id"] for r in pages})
    assert len(questions) == len({r["id"] for r in questions})
    return pages, questions, texts


def run(universe):
    pages, questions, texts = inputs(universe)
    ids = [r["id"] for r in pages]
    pages_by_file = {}
    spans = []
    units = []
    for i, r in enumerate(pages):
        key = r["id"]
        t = texts[key]
        # The first synthetic OCR filename was added when the scan reading copy was produced.
        # Strip it uniformly from the search index and retain exact subsequent source offsets.
        skip = (t.index("\n") + 1) if r["collection"] == "scan" and t.startswith("# ") else 0
        body = t[skip:]
        pages_by_file.setdefault(r["file"], []).append(i)
        if body.strip():
            doc = Source(key, body)
            for s in doc.windows(doc.root, 500):
                spans.append((i, s.lo + skip, s.hi + skip))
                units.append(body[s.lo : s.hi])
    # Match the original text-only baseline for a document whose readable text is entirely empty.
    nonempty = {pages[i]["file"] for i, _, _ in spans}
    for doc, inds in pages_by_file.items():
        if doc not in nonempty:
            for i in inds:
                spans.append((i, 0, 0))
                units.append("")
    whole = [
        texts[r["id"]].split("\n", 1)[1]
        if r["collection"] == "scan" and texts[r["id"]].startswith("# ")
        else texts[r["id"]]
        for r in pages
    ]
    dest = OUT / "rankings" / universe
    dest.mkdir(parents=True, exist_ok=True)
    with DenseEncoder(pdf.DATA / f"visual-search-text-{universe}.sqlite") as enc:
        # Copy content-addressed vectors that match the exact encoder revision. Query encoding is always fresh.
        prev = pdf.DATA / "mmlong-discovery-ocr.sqlite"
        enc.cache.execute("ATTACH DATABASE ? AS prior", (str(prev),))
        with enc.cache:
            enc.cache.execute("INSERT OR IGNORE INTO main.vectors SELECT * FROM prior.vectors")
        enc.cache.execute("DETACH DATABASE prior")
        start = perf_counter()
        flat, full = Hybrid(units, enc), Hybrid(whole, enc)
        cold = perf_counter() - start
        records, timing = {}, []
        try:
            for q in questions:
                start = perf_counter()
                vec = enc.encode([q["question"]], cache=False)[0]
                e = perf_counter()
                order = np.argsort(-flat.scores(q["question"], vec), kind="stable")
                lead = list(dict.fromkeys(spans[i][0] for i in order))
                a = perf_counter()
                order2 = np.argsort(-full.scores(q["question"], vec), kind="stable").tolist()
                b = perf_counter()
                records[q["id"]] = dict(passage=lead, page=order2, bestSpans=[spans[i] for i in order[:35]])
                timing.append(
                    dict(
                        id=q["id"], encodeMs=(e - start) * 1000, passageRankMs=(a - e) * 1000, pageRankMs=(b - a) * 1000
                    )
                )
        finally:
            flat.db.close()
            full.db.close()
    store(dest / "text.json.gz", dict(ids=ids, results=records))
    if not (dest / "text-cost.json").is_file():
        study.qc.save(
            dest / "text-cost.json",
            dict(cacheAssistedBuildSeconds=cold, passageRows=len(units), pageRows=len(whole), perQuery=timing),
        )
    if universe == "pdf":
        previous = study.read(study.RECORDS / "published-pdf-ocr/library-discovery.json")
        for r in previous["rows"]:
            for orig, current in (("page", "page"), ("passage", "passage")):
                rebuilt = [[pages[i]["file"], pages[i]["page"]] for i in records[r["id"]][current][:5]]
                assert rebuilt == r["ranked"][orig], (r["id"], orig, rebuilt, r["ranked"][orig])
    print(universe, len(questions), len(pages), len(units), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("universe", choices=UNIVERSES)
    run(cli.parse_args().universe)
