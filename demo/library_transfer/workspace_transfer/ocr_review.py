"""Prepare a deterministic OCR fidelity sample against original source pixels."""

import gzip
import hashlib
import json
import tempfile
from pathlib import Path

from PIL import Image

from . import build, pages

OUT = build.OUT / "ocr-source-audit"


def run():
    OUT.mkdir(exist_ok=True)
    originals = build.study.read(build.INPUTS / "researcher.json")["files"]
    source = build.CACHE / "input/researcher"
    groups = {"png": [], "pdf": []}
    for f in originals:
        fmt = Path(f["path"]).suffix.lower()[1:]
        if fmt not in groups:
            continue
        payload = json.loads(
            gzip.decompress((build.OUT / "researcher/intake" / (f["source_id"] + ".json.gz")).read_bytes())
        )
        by_page = {}
        for atom in payload["atoms"]:
            loc = atom["location"]
            if loc["type"] != "ocrLine" or sum(c.isalpha() for c in atom["text"]) < 2:
                continue
            rank = hashlib.sha256(
                f"worksurface-ocr-source-v1/{f['source_id']}/{loc['page']}/{loc['line']}".encode()
            ).hexdigest()
            item = (rank, atom, f, fmt)
            if loc["page"] not in by_page or rank < by_page[loc["page"]][0]:
                by_page[loc["page"]] = item
        groups[fmt].extend(by_page.values())
    rows = []
    for fmt in groups:
        for rank, atom, f, kind in sorted(groups[fmt], key=lambda x: x[0])[:3]:
            loc = atom["location"]
            path = source / f["path"]
            with tempfile.TemporaryDirectory() as tmp:
                img = path if kind == "png" else pages.render_page(path, loc["page"], tmp)
                assert pages.pixels(img)[2] == loc["pixelsSHA"]
                box = loc["box"]
                with Image.open(img) as bitmap:
                    crop = bitmap.crop(
                        (
                            max(0, box["x0"] - 4),
                            max(0, box["y0"] - 3),
                            min(bitmap.width, box["x1"] + 4),
                            min(bitmap.height, box["y1"] + 3),
                        )
                    )
                    dest = OUT / (rank[:15] + ".png")
                    crop.save(dest)
            rows.append(
                dict(
                    id=rank[:15],
                    source=str(path),
                    revision=f["sha256"],
                    format=kind,
                    page=loc["page"],
                    box=box,
                    crop=str(dest.resolve()),
                    transcription=atom["text"],
                )
            )
    data = dict(
        rubric=(
            "Compare the transcription to the original pixels. Mark exact (ignoring "
            "inconsequential whitespace), partial (recognizable text with substitutions), "
            "wrong, or illegible, and give a short reason. Count every card. Selection uses the "
            "lowest SHA per raster page and then three pages for each of direct PNG and OCRed "
            "PDFs, among lines with at least two letters. Some pages from the same PDF are "
            "expected."
        ),
        cards=rows,
    )
    (OUT / "blind.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(len(rows))


if __name__ == "__main__":
    run()
