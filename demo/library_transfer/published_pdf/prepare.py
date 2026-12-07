"""Select untouched PDF and question samples, verify public Git blobs and record local source bindings."""

import argparse
import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from demo.library_transfer.eval import study

DATA = Path("/private/tmp/library-public-bench")
OUT = study.RECORDS / "published-pdf"
REV = "d73f0dc0be7e0a2ff6a403d5fe65fcd96461f384"
V2 = "3aba3c6831a432ee882f763435f9ebe92ab75ed9"


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def select():
    original = study.read(DATA / "mmlong-original.json")
    corrected = study.read(DATA / "mmlong-corrections.json")
    assert original["sha"] == REV and corrected["sha"] == V2
    trees = [{r["path"]: r for r in root["tree"]} for root in (original, corrected)]
    questions = DATA / "mmlong-samples-v2.json"
    assert blob(questions.read_bytes()) == trees[1]["data/samples.json"]["sha"]
    genres = defaultdict(set)
    bydoc = defaultdict(list)
    for q in study.read(questions):
        genres[q["doc_type"]].add(q["doc_id"])
        bydoc[q["doc_id"]].append(q["question"])
    salt = "library-published-pdf-20261206:"

    def order(s):
        return hashlib.sha256((salt + s).encode()).hexdigest()

    files = []
    for genre, docs in sorted(genres.items()):
        for i, doc in enumerate(sorted(docs, key=order)[:4]):
            src = trees[0]["data/documents/" + doc]
            assert Path(doc).name == doc
            qs = sorted(bydoc[doc], key=lambda q: order(doc + "/" + q))
            assert len(qs) >= 2 and len(set(qs)) == len(qs)
            files.append(
                dict(
                    panel="AB"[i % 2],
                    genre=genre,
                    name=doc,
                    blob=src["sha"],
                    bytes=src["size"],
                    questions=qs,
                    native=qs[:2],
                )
            )
    assert len(files) == 28
    seal = dict(
        revision=REV,
        annotationRevision=V2,
        annotationBlob=blob(questions.read_bytes()),
        protocol=study.filehash(Path(__file__).with_name("protocol.md")),
        selection=study.filehash(Path(__file__)),
        files=files,
    )
    study.write_once(OUT / "selection.json", seal)
    return files


def fetch(f):
    path = DATA / "mmlong-documents" / f["name"]
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        url = (
            "https://raw.githubusercontent.com/mayubo2333/MMLongBench-Doc/"
            + REV
            + "/data/documents/"
            + quote(f["name"])
        )
        with urlopen(url, timeout=90) as source:
            pdf = source.read()
        assert len(pdf) == f["bytes"] and blob(pdf) == f["blob"] and pdf.startswith(b"%PDF-")
        tmp = path.with_suffix(".download")
        tmp.write_bytes(pdf)
        tmp.replace(path)
    assert blob(path.read_bytes()) == f["blob"]
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    files = select()
    print(
        len(files),
        "PDFs,",
        sum(len(z["questions"]) for z in files),
        "published questions,",
        sum(z["bytes"] for z in files),
        "bytes",
        flush=True,
    )
    if args.fetch:
        with ThreadPoolExecutor(4) as pool:
            for p in pool.map(fetch, files):
                print("Verified", p.name, flush=True)
