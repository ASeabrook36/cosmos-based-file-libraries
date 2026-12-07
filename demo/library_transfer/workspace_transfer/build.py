"""Build untouched transfer libraries from raw manifests using the previously sealed intake/index code."""

import argparse
import gzip
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.workspace_build import index, intake, intake_audit
from demo.library_transfer.workspace_transfer import pages

PANELS = ("researcher", "logistics_manager", "operations_manager")
OUT = study.RECORDS / "workspace-transfer"
INPUTS = study.RECORDS / "worksurface-transfer-input"
INTAKE_LOCK = study.RECORDS / "workspace-build" / "intake-lock.json"
INDEX_LOCK = study.RECORDS / "workspace-build" / "product_manager" / "index-lock.json"
CACHE = Path("/private/tmp/library-public-bench/worksurface")


def configure():
    old = study.read(INTAKE_LOCK)
    previous = study.read(INDEX_LOCK)
    assert intake.digest(Path(intake.__file__).read_bytes()) == old["code"]["intake.py"]
    assert intake.digest(Path(intake_audit.__file__).read_bytes()) == old["code"]["intake_audit.py"]
    assert study.filehash(Path(index.__file__)) == previous["indexCode"]
    assert study.filehash(index.HERE / "protocol.md") == previous["protocol"]
    # Routing globals only, in this CLI process. Both frozen modules remain byte-identical.
    index.OUT = OUT
    index.INPUTS = INPUTS
    index.CACHE = CACHE


def ingest(panel):
    configure()
    dest = OUT / panel
    rawroot = CACHE / "input" / panel
    manifest_path = INPUTS / (panel + ".json")
    files = study.read(manifest_path)["files"]
    target = dest / "intake"
    started = time.perf_counter()
    if not (target / "complete.json").exists():
        with patch.object(intake, "extract_file", pages.cached):
            intake.ingest_manifest(manifest_path, rawroot, target)
    manifest = study.read(target / "complete.json")
    assert manifest["inputManifestSHA256"] == study.filehash(manifest_path)
    assert manifest["parserSHA256"] == study.filehash(Path(intake.__file__))
    assert [f["source_id"] for f in files] == [f["id"] for f in manifest["files"]]
    checked = []
    coverage = {}
    embedded = []
    for source, r in zip(files, manifest["files"], strict=True):
        original = rawroot / r["path"]
        assert source["sha256"] == r["revision"] == study.filehash(original)
        blob = (target / r["filename"]).read_bytes()
        assert intake.digest(blob) == r["gzipSHA256"]
        data = gzip.decompress(blob)
        assert intake.digest(data) == r["payloadSHA256"]
        payload = json.loads(data)
        if payload["format"] in {"pdf", "png"}:
            checked.append(pages.verify(original, payload))
        else:
            checked.append(intake_audit.verify_file(original, payload))
        fmt = r["format"]
        stats = coverage.setdefault(fmt, Counter())
        stats["files"] += 1
        stats[r["status"]] += 1
        stats["sourceBytes"] += r["bytes"]
        stats["atoms"] += r["atoms"]
        stats["contextAtoms"] += r["contextAtoms"]
        if r["errors"]:
            stats["filesWithDeclaredErrors"] += 1
        if fmt in ("pdf", "png"):
            with original.open("rb") as f:
                b = f.read(16)
            if b.startswith(b"%PDF-"):
                stats["nativePDFSignatures"] += 1
            if b.startswith(b"\x89PNG\r\n\x1a\n"):
                stats["nativePNGSignatures"] += 1
            for page in payload["pages"]:
                stats["physicalPages"] += 1
                stats["nativeTextLines"] += page["nativeLines"]
                stats["ocrTextLines"] += page["ocrLines"]
                if page["nativeLines"]:
                    stats["nativeTextPages"] += 1
                if "ocrStatus" in page:
                    stats["ocrAttemptedPages"] += 1
                    stats["ocrRecognizedPages" if page["ocrLines"] else "noRecognizedTextPages"] += 1
                    if page["ocrStatus"] == "error":
                        stats["ocrErrorPages"] += 1
        if fmt == "html" and r["atoms"]:
            stats["sourceMarkupAsText"] += 1
        if r["notes"]:
            embedded.append(dict(id=r["id"], format=fmt, notes=r["notes"]))
    report = dict(
        panel=panel,
        files=len(files),
        originalManifest=study.filehash(manifest_path),
        intakeManifest=study.filehash(target / "complete.json"),
        originalBytes=sum(f["bytes"] for f in files),
        parser=manifest["parserSHA256"],
        coordinateVerifier=study.filehash(Path(intake_audit.__file__)),
        extension=pages.provenance(),
        coverage=coverage,
        notes=embedded,
        reopened=checked,
        atoms=sum(x["atoms"] for x in checked),
        edges=sum(x["edges"] for x in checked),
        extractSeconds=manifest["elapsedSeconds"],
    )
    report["verificationSHA"] = intake.digest(intake.wire(checked))
    study.write_once(dest / "intake-audit.json", report)
    print(panel, len(files), manifest["coverage"], report["atoms"], round(time.perf_counter() - started, 1), flush=True)


def verify_indices(panel):
    dest = OUT / panel
    directory = CACHE / "local-index-v1" / panel
    current = study.read(dest / "index-lock.json")
    assert all(study.filehash(directory / name) == val for name, val in current["files"].items())
    docs = json.loads(gzip.decompress((directory / "documents.json.gz").read_bytes()))
    sources = {r["source_id"]: r for r in study.read(INPUTS / (panel + ".json"))["files"]}
    counts = Counter()
    for page in docs:
        r = sources[page["id"]]
        assert page["revision"] == r["sha256"]
        original = json.loads(gzip.decompress((dest / "intake" / (page["id"] + ".json.gz")).read_bytes()))
        expected = {a["id"]: a for a in original["atoms"]}
        for a in page["atoms"]:
            text = page["text"][a["start"] : a["end"]]
            if a["kind"] == "filename":
                assert not expected and text == Path(r["path"]).name
                counts["filenameOnly"] += 1
            else:
                given = expected[a["id"]]
                assert text == given["text"] or (a["location"]["type"] == "json" and json.loads(text) == given["text"])
                assert a["context"] == given["context"] and a["location"] == given["location"]
                counts["originalAtoms"] += 1
    passage = {}
    for size in index.WIDTHS:
        spans = np.load(directory / f"passages-{size}.npy", mmap_mode="r", allow_pickle=False)
        vector = np.load(directory / f"vectors-{size}.npy", mmap_mode="r", allow_pickle=False)
        assert len(spans) == len(vector)
        with closing(sqlite3.connect(f"file:{directory / f'passages-{size}.sqlite'}?mode=ro", uri=True)) as db:
            seen = 0
            for (i, lo, hi), (title_and_text,) in zip(
                spans, db.execute("SELECT body FROM item ORDER BY rowid"), strict=True
            ):
                doc = docs[i]
                assert title_and_text == doc["title"] + "\n" + doc["text"][lo:hi] and lo < hi
                seen += 1
        passage[size] = dict(vectors=len(vector), denseDimensions=vector.shape[1], sourceWindowsReopened=seen)
    positions = np.load(directory / "regions.npy", mmap_mode="r", allow_pickle=False)
    byid = [{a["id"]: a for a in d["atoms"]} for d in docs]
    with closing(sqlite3.connect(f"file:{directory / 'regions.sqlite'}?mode=ro", uri=True)) as db:
        for (docid, atomid), (title, labels, body) in zip(
            positions, db.execute("SELECT title,headers,body FROM item ORDER BY rowid"), strict=True
        ):
            doc = docs[docid]
            a = doc["atoms"][atomid]
            txt = doc["text"]
            assert title == doc["title"] and body == txt[a["start"] : a["end"]]
            parents = [byid[docid][k] for k in a["context"]]
            assert labels == "\n".join(txt[p["start"] : p["end"]] for p in parents)
    report = dict(
        panel=panel,
        indexLock=study.filehash(dest / "index-lock.json"),
        filesChecked=len(current["files"]),
        originalManifest=study.filehash(INPUTS / (panel + ".json")),
        intakeAudit=study.filehash(dest / "intake-audit.json"),
        documents=len(docs),
        regionsReopened=len(positions),
        actualCoverage=dict(counts),
        passage=passage,
        totalIndexBytes=sum((directory / name).stat().st_size for name in current["files"]),
        library=str(directory),
        counts=current["counts"],
        indexSeconds=current["buildSeconds"],
    )
    study.write_once(dest / "verified-index.json", report)
    print(panel, "verified", report["actualCoverage"], passage, flush=True)


def build(panel, part):
    configure()
    if part in ("all", "intake"):
        ingest(panel)
    if part in ("all", "index"):
        assert (OUT / panel / "intake-audit.json").exists()
        index.build(panel)
        verify_indices(panel)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("panel", choices=PANELS)
    p.add_argument("part", choices=["all", "intake", "index"], default="all", nargs="?")
    a = p.parse_args()
    build(a.panel, a.part)
