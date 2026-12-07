"""Common original-coordinate native PDF and local OCR projection, independent of held-out tasks."""

import gzip
import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image

from demo.library_transfer.published_pdf.search import tool
from demo.library_transfer.workspace_build import intake

HERE = Path(__file__).parent
CACHE = Path("/private/tmp/library-public-bench/worksurface")
LANG = CACHE / "ocr-language"
MODULES = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
DPI = 160
ORIGINAL = intake.extract_file


def provenance():
    files = {str(tool(k)): intake.digest(Path(tool(k)).read_bytes()) for k in ["pdftotext", "pdftoppm"]}
    for f in [
        HERE / "local_ocr.cjs",
        HERE / "pages.py",
        LANG / "eng.traineddata",
        LANG / "chi_sim.traineddata",
        MODULES / "tesseract.js/package.json",
        MODULES / "tesseract.js-core/package.json",
    ]:
        files[str(f)] = intake.digest(f.read_bytes())
    return dict(
        files=files,
        dpi=DPI,
        ocrLanguages=["eng", "chi_sim"],
        tesseractJS="7.0.0",
        languageSource="https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0",
        nativeVersion=subprocess.run([tool("pdftotext"), "-v"], capture_output=True, text=True).stderr.splitlines()[0],
    )


def ocr(img):
    proc = subprocess.run(
        ["node", str(HERE / "local_ocr.cjs"), str(MODULES), str(LANG), str(img)],
        capture_output=True,
        timeout=110,
        check=True,
    )
    return json.loads(proc.stdout)


def pixels(img):
    with Image.open(img) as image:
        rgb = image.convert("RGB")
        return rgb.width, rgb.height, hashlib.sha256(rgb.tobytes()).hexdigest()


def sparse(s):
    # A lone printed page number can coexist with a whole page of scanned text.
    content = re.sub(r"\s", "", s)
    return not any(c.isalpha() for c in content) and len(content) <= 9


def native_pages(path):
    x = subprocess.run(
        [tool("pdftotext"), "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, check=True, timeout=110
    )
    pages = x.stdout.decode().split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


def render_page(path, page, folder):
    prefix = Path(folder) / f"page-{page}"
    subprocess.run(
        [
            tool("pdftoppm"),
            "-f",
            str(page),
            "-l",
            str(page),
            "-r",
            str(DPI),
            "-singlefile",
            "-png",
            str(path),
            str(prefix),
        ],
        capture_output=True,
        timeout=90,
        check=True,
    )
    return prefix.with_suffix(".png")


def read_media(record, path):
    data = path.read_bytes()
    assert len(data) == record["bytes"] and intake.digest(data) == record["sha256"]
    extension = path.suffix.lower()[1:]
    out = intake.Builder()
    pages = []
    errors = []
    if extension == "pdf":
        text_pages = native_pages(path)
    else:
        text_pages = [""]
    with tempfile.TemporaryDirectory() as scratch:
        for page, orig in enumerate(text_pages, 1):
            current = dict(page=page, sourceCharacters=len(orig), nativeLines=0, ocrLines=0)
            if orig.strip():
                cursor = 0
                for i, line in enumerate(orig.splitlines(keepends=True), 1):
                    body = line.rstrip("\r\n")
                    if body.strip():
                        out.add(
                            body, dict(type="pdfLine", page=page, line=i, start=cursor, end=cursor + len(body)), "line"
                        )
                        current["nativeLines"] += 1
                    cursor += len(line)
            if sparse(orig):
                try:
                    img = path if extension == "png" else render_page(path, page, scratch)
                    width, height, sha = pixels(img)
                    current.update(width=width, height=height, pixelsSHA=sha)
                    for i, x in enumerate(ocr(img), 1):
                        out.add(
                            x["text"],
                            dict(
                                type="ocrLine",
                                page=page,
                                line=i,
                                box=x["box"],
                                width=width,
                                height=height,
                                pixelsSHA=sha,
                                confidence=x["confidence"],
                            ),
                            "line",
                        )
                        current["ocrLines"] += 1
                    current["ocrStatus"] = "recognized" if current["ocrLines"] else "no recognized text"
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    current["ocrStatus"] = "error"
                    errors.append(f"Page {page} OCR: {type(e).__name__}")
            pages.append(current)
    return dict(
        id=record["source_id"],
        revision=record["sha256"],
        format=extension,
        title=path.name,
        path=record["path"],
        method="pdftotext-layout+local-tesseract" if extension == "pdf" else "local-tesseract",
        status="readable" if out.atoms else "opaque",
        atoms=out.atoms,
        pages=pages,
        errors=errors,
        notes=["OCR text is machine-transcribed; reopen the original source pixel box."]
        if any("ocrStatus" in x for x in pages)
        else [],
    )


def cached(record, path):
    path = Path(path)
    if path.suffix.lower() not in {".pdf", ".png"}:
        return ORIGINAL(record, path)
    dest = CACHE / "transfer-page-cache" / record["sha256"]
    lock = intake.digest(intake.wire(provenance()))
    loc = dest / (lock + ".json.gz")
    if loc.exists():
        p = json.loads(gzip.decompress(loc.read_bytes()))
        p.update(id=record["source_id"], path=record["path"], title=path.name)
        return p
    try:
        result = read_media(record, path)
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as e:
        result = dict(
            id=record["source_id"],
            title=path.name,
            path=record["path"],
            revision=record["sha256"],
            format=path.suffix[1:].lower(),
            method="native-page-decoding-failed",
            status="opaque",
            atoms=[],
            pages=[],
            errors=[type(e).__name__],
            notes=[],
        )
    dest.mkdir(parents=True, exist_ok=True)
    temp = dest / f".partial-{os.getpid()}.gz"
    temp.write_bytes(gzip.compress(intake.wire(result), mtime=0))
    temp.replace(loc)
    print(path.name[:40], len(result["pages"]), "pages", len(result["atoms"]), "lines", flush=True)
    return result


def verify(path, payload):
    assert intake.digest(path.read_bytes()) == payload["revision"]
    originals = native_pages(path) if payload["format"] == "pdf" else [""]
    statuses = {p["page"]: p for p in payload["pages"]}
    kinds = Counter()
    ids = set()
    witness = []
    with tempfile.TemporaryDirectory() as tmp:
        for page, meta in statuses.items():
            if "pixelsSHA" in meta:
                img = path if payload["format"] == "png" else render_page(path, page, tmp)
                assert pixels(img) == (meta["width"], meta["height"], meta["pixelsSHA"])
        for a in payload["atoms"]:
            loc = a["location"]
            page = loc["page"]
            k = loc["type"]
            assert not a["context"] and a["id"] not in ids
            ids.add(a["id"])
            if k == "pdfLine":
                orig = originals[page - 1]
                assert orig[loc["start"] : loc["end"]] == a["text"]
            else:
                assert k == "ocrLine" and loc["pixelsSHA"] == statuses[page]["pixelsSHA"]
                box = loc["box"]
                assert 0 <= box["x0"] < box["x1"] <= loc["width"] and 0 <= box["y0"] < box["y1"] <= loc["height"]
            kinds[k] += 1
            witness.append((payload["id"], a["id"], intake.digest(a["text"].encode())))
    return dict(
        id=payload["id"],
        status=payload["status"],
        kinds=dict(kinds),
        atoms=len(ids),
        contextual=0,
        edges=0,
        witnessSHA256=intake.digest(intake.wire(witness)),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("panel")
    a = parser.parse_args()
    root = CACHE / "input" / a.panel
    for record in json.loads((intake.RECORDS / "worksurface-transfer-input" / (a.panel + ".json")).read_bytes())[
        "files"
    ]:
        if Path(record["path"]).suffix.lower() in {".pdf", ".png"}:
            cached(record, root / record["path"])
