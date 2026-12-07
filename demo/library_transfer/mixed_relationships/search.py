"""Run the identical guarded reader and controls across complete mixed libraries with opaque questions."""

import argparse
import gzip
import json
import random
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import prepare, reader, serving
from demo.library_transfer.reader import DenseEncoder

ROOT = study.RECORDS / "mixed-relationships"
METHODS = ("flat", "nearby", "independent", "linked", "guarded")


def freeze():
    here = Path(__file__)
    ROOT.mkdir(exist_ok=True)
    study.write_once(
        ROOT / "reader-lock.json",
        dict(
            files={
                str(p.relative_to(study.ROOT)): study.filehash(p)
                for p in (here, here.with_name("reader_protocol.md"), Path(serving.__file__), Path(reader.__file__))
            },
            methods=list(METHODS),
            budgets=[900, 1900],
            primaryScope="library",
            rule="One declared pair with both endpoints independently relevant; otherwise exactly ordinary passages.",
        ),
    )


def library(panel_root):
    manifest = study.read(panel_root / "library.json")
    lib = reader.Library(manifest["linkedTables"])
    for item in manifest["documents"]:
        path = panel_root / item["path"]
        assert study.filehash(path) == item["sha256"]
        text = path.read_bytes().decode("utf-8")
        doc = item["document"]
        assert doc not in lib.sources
        src = lib.register(doc, item["title"], text.split("\n"), dict(path=item["path"], sha256=item["sha256"]))
        for node in src.windows(190, 20):
            unit = (reader.Span(doc, node.lo, node.hi),)
            lib.flat.append(unit)
            lib.parts.append(unit)
    return lib


def run(panel):
    freeze()
    base = ROOT / panel
    sources = base / "library.json"
    public = base / "questions.json"
    dest = base / "whole-library"
    dest.mkdir(exist_ok=True)
    start = perf_counter()
    lib = library(base)
    projection_seconds = perf_counter() - start
    reader.store(
        dest / "sources.json.gz",
        dict(
            texts={d: v.text for d, v in lib.sources.items()}, origins=lib.origins, titles=lib.titles, tables=lib.tables
        ),
    )
    study.write_once(
        dest / "inputs.json",
        dict(
            corpus=study.filehash(sources),
            questions=study.filehash(public),
            reader=study.filehash(ROOT / "reader-lock.json"),
            scope="whole authorized test library",
        ),
    )
    private_cache = prepare.DATA / f"mixed-relationship-index-{panel}.sqlite"
    times = []
    with DenseEncoder(private_cache) as encoder:
        index = serving.Search(lib, encoder)
        try:
            costs = dest / "index.json"
            if not costs.exists():
                study.qc.save(
                    costs,
                    dict(
                        projectionSeconds=projection_seconds,
                        representations=index.build,
                        edgeBytes=index.links["linked"].nbytes,
                        edges=len(lib.edges),
                        documents=len(lib.sources),
                        sourcesBytes=sum(len(v.text.encode()) for v in lib.sources.values()),
                        encodedStrings=encoder.inferred,
                        warmCacheHits=encoder.warm_hits,
                    ),
                )
            for item in study.read(public):
                qid, question = item["id"], item["question"]
                filename = dest / (prepare.sha(qid)[:20] + ".json.gz")
                if filename.is_file():
                    continue
                views = {}
                methods = list(METHODS)
                random.Random(prepare.sha("order/" + qid)).shuffle(methods)
                for method in methods:
                    for cap in (900, 1900):
                        view, timing = index.retrieve(question, method, cap)
                        views[f"{method}/{cap}"] = dict(**view, route=timing["route"], reason=timing["reason"])
                        times.append(dict(id=qid, method=method, cap=cap, **timing))
                for cap in (900, 1900):
                    guarded = views[f"guarded/{cap}"]
                    if guarded["route"] == "flat":
                        assert guarded["ranges"] == views[f"flat/{cap}"]["ranges"]
                        assert guarded["sha256"] == views[f"flat/{cap}"]["sha256"]
                reader.store(filename, dict(id=qid, views=views))
                # Save metrics separately so a restart can retain both the immutable evidence and completed timings.
                reader.store(dest / (prepare.sha(qid)[:20] + ".time.json.gz"), times[-len(METHODS) * 2 :])
        finally:
            index.close()
    reads = {}
    for item in study.read(public):
        key = prepare.sha(item["id"])[:20]
        p = dest / (key + ".json.gz")
        rows = json.loads(gzip.decompress(p.read_bytes()))
        assert rows["id"] == item["id"] and len(rows["views"]) == len(METHODS) * 2
        reads[item["id"]] = study.filehash(p)
    study.write_once(dest / "complete.json", dict(questions=reads, source=study.filehash(dest / "sources.json.gz")))
    print(panel, len(reads), "complete", flush=True)


if __name__ == "__main__":
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("action", choices=("freeze", "run"))
    command.add_argument("panel", nargs="?", choices="AB")
    args = command.parse_args()
    if args.action == "freeze":
        freeze()
    elif args.panel:
        run(args.panel)
    else:
        command.error("Choose a panel")
