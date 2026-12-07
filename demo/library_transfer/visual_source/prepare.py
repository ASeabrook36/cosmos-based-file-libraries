"""Bind original page images and equally priced source windows to the neutral scan questions."""

import argparse
import hashlib
import math
import statistics
from pathlib import Path

from PIL import Image

from demo.library_transfer.eval import study

HERE = Path(__file__).resolve().parent
REVISION = "13619c00b32b50729b6e50b4bb0aa4b355698f3f"
AREA = 700_000
ARMS = ("ocr", "page", "serial", "layout")


def cropbox(meta, view):
    lines = []
    for s in view["sources"]:
        line = s["start_line"] - 2
        if line < 0 or line in lines:
            continue
        lines.append(line)
        if len(lines) >= 4:
            break
    h, w = meta["height"], meta["width"]
    yc = statistics.median(sum(meta["lines"][n]["bounding_box"][1::2]) / 4 for n in lines) if lines else h / 2
    band = round(0.54 * h)
    y = max(0, min(h - band, round(yc - band / 2)))
    return 0, y, w, y + band


def render(image, box):
    source = image.crop(box)
    ratio = math.sqrt(AREA / (source.width * source.height))
    size = (max(1, round(source.width * ratio)), max(1, round(source.height * ratio)))
    return source.resize(size, Image.Resampling.LANCZOS).convert("RGB")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("records", "cache", "rendered"):
        p.add_argument("--" + n, type=Path, required=True)
    a = p.parse_args()
    for panel in ("A", "B"):
        root = a.records / ("visual-" + panel.lower())
        root.mkdir(exist_ok=True)
        source = a.records / "scans" / panel
        pages = study.read(source / "geometry.json")
        scope = study.read(source / "scope.json")
        views = {r["id"]: r for r in study.read(a.records / ("scan-" + panel.lower() + "-views.json"))}
        questions = sorted(
            views, key=lambda key: hashlib.sha256(("library-visual-pair-v1/" + key).encode()).hexdigest()
        )[:24]
        result = []
        for key in questions:
            row = views[key]
            doc = scope[key]
            meta = pages[doc]
            image_path = a.cache / (key + ".png")
            receipt = study.read(a.cache / (key + ".json"))
            assert (
                receipt["revision"] == REVISION
                and receipt["id"] == key
                and receipt["sha256"] == study.filehash(image_path)
            )
            with Image.open(image_path) as img:
                w, h = img.size
                assert (w, h) == (meta["width"], meta["height"])
                full = (0, 0, w, h)
                variants = {"ocr": None}
                for name, box in (
                    ("page", full),
                    ("serial", cropbox(meta, row["arms"]["serial500"])),
                    ("layout", cropbox(meta, row["arms"]["layout500"])),
                ):
                    sourceimg = render(img, box)
                    dest = a.rendered / (panel + "-" + key + "-" + name + ".png")
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    sourceimg.save(dest, optimize=False)
                    variants[name] = dict(
                        asset=dest.name,
                        imageSHA256=study.filehash(dest),
                        originalImageSHA256=receipt["sha256"],
                        originalPixels=[w, h],
                        renderedPixels=list(sourceimg.size),
                        originalBox=list(box),
                        pageBoxPercent=[
                            round(100 * box[0] / w, 1),
                            round(100 * box[1] / h, 1),
                            round(100 * box[2] / w, 1),
                            round(100 * box[3] / h, 1),
                        ],
                    )
            result.append(
                dict(id=key, document=doc, question=row["question"], ocr=row["arms"]["flat"]["text"], variants=variants)
            )
        study.write_once(root / "inputs.json", result)
        study.write_once(
            root / "design.json",
            dict(
                sourceRevision=REVISION,
                inputs=study.filehash(root / "inputs.json"),
                sourceFiles={f: study.filehash(source / f) for f in ("gold.json", "geometry.json", "scope.json")},
                implementation={
                    f: study.filehash(HERE / f) for f in ("protocol.md", "prepare.py", "native.py", "trial.py")
                },
                models=study.native.MODELS,
                area=AREA,
                arms=ARMS,
            ),
        )
        print(panel, len(result), flush=True)


if __name__ == "__main__":
    main()
