"""Bind all original page images, OCR text and neutral questions before running visual retrieval."""

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

from PIL import Image

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import ocr_control, search
from demo.library_transfer.published_pdf import prepare as pdf

from . import weights

OUT = study.RECORDS / "visual-library-search"
ROOT = weights.ROOT
SCAN_REVISION = "13619c00b32b50729b6e50b4bb0aa4b355698f3f"


def seal():
    here = Path(__file__).parent
    files = [
        here / "protocol.md",
        Path(__file__),
        Path(weights.__file__),
        pdf.OUT / "selection.json",
        ocr_control.OUT / "library-discovery.json",
    ]
    for p in "AB":
        files.extend(study.RECORDS / "scans" / p / x for x in ("provenance.json", "scope.json", "gold.json"))
    study.write_once(
        OUT / "source-lock.json",
        dict(
            model=weights.MODEL,
            revision=weights.REVISION,
            inputs={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
        ),
    )


def build(collection):
    seal()
    start = perf_counter()
    docs, qs, refs, texts = [], [], {}, {}

    def page(key, file, number, image, body, imagehash, family, panel):
        with Image.open(image) as im:
            w, h = im.size
            im.verify()
        assert w > 0 and h > 0 and study.filehash(image) == imagehash
        docs.append(
            dict(
                id=key,
                file=file,
                page=number,
                image=str(image),
                imageSHA256=imagehash,
                width=w,
                height=h,
                collection=collection,
                family=family,
                panel=panel,
            )
        )
        texts[key] = body

    if collection == "pdf":
        labels = {(r["doc_id"], r["question"]): r for r in study.read(pdf.DATA / "mmlong-samples-v2.json")}
        manifest = study.read(pdf.OUT / "selection.json")
        for f in manifest["files"]:
            name = f["name"]
            assert pdf.blob((search.ROOT / name).read_bytes()) == f["blob"]
            pages = ocr_control.recognize(name)
            with ThreadPoolExecutor(max_workers=3) as pool:
                ready = pool.map(lambda i, n=name: search.render(n, i), range(len(pages)))
                keys = []
                for i, (image, body) in enumerate(zip(ready, pages, strict=True), 1):
                    key = "P" + study.qc.digest((name + "/" + str(i)).encode())[:16]
                    keys.append(key)
                    page(key, name, i, search.CACHE / image["asset"], body, image["sha256"], f["genre"], f["panel"])
            for q in f["questions"]:
                uid = study.qc.digest((name + "\0" + q).encode())[:18]
                qs.append(dict(id=uid, question=q))
                label = labels[name, q]
                nums = ast.literal_eval(label["evidence_pages"])
                refs[uid] = dict(
                    file=name,
                    pages=[keys[n - 1] for n in nums if 1 <= n <= len(keys)],
                    rawPages=nums,
                    panel=f["panel"],
                    family=f["genre"],
                    collection=collection,
                    answerable=str(label["answer"]).strip().casefold() != "not answerable",
                    validPageNumbers=all(1 <= n <= len(keys) for n in nums),
                )
    else:
        cache = pdf.DATA / "docvqa" / ("pinned-image-cache-" + SCAN_REVISION)
        for split in "AB":
            base = study.RECORDS / "scans" / split
            scope = study.read(base / "scope.json")
            prov = study.read(base / "provenance.json")["files"]
            for q in study.read(base / "gold.json"):
                uid = q["id"]
                name = scope[uid]
                image = cache / (uid + ".png")
                r = study.read(cache / (uid + ".json"))
                assert r["id"] == uid and r["revision"] == SCAN_REVISION
                body = (base / "corpus" / name).read_text()
                assert study.filehash(base / "corpus" / name) == prov[name]["sourceSHA256"]
                key = "S" + uid
                page(key, name, 1, image, body, r["sha256"], "Scans", split)
                qs.append(dict(id=uid, question=q["question"]))
                refs[uid] = dict(
                    file=name,
                    pages=[key],
                    rawPages=[1],
                    panel=split,
                    family="Scans",
                    collection=collection,
                    answerable=True,
                    validPageNumbers=True,
                )
    source = OUT / collection
    study.write_once(source / "pages.json", docs)
    study.write_once(source / "questions.json", qs)
    study.write_once(source / "references.json", refs)
    from demo.library_transfer.linked_tables.reader import store

    store(source / "texts.json.gz", texts)
    study.write_once(
        source / "ready.json",
        {n: study.filehash(source / n) for n in ("pages.json", "questions.json", "references.json", "texts.json.gz")},
    )
    if not (source / "render-and-load-cost.json").exists():
        study.qc.save(
            source / "render-and-load-cost.json",
            dict(seconds=perf_counter() - start, n=len(docs), includesPreviouslyRenderedPages=True),
        )
    print(collection, len(docs), len(qs), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("collection", choices=("pdf", "scan"))
    build(cli.parse_args().collection)
