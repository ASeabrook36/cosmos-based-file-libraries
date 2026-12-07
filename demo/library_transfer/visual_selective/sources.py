"""Install only selected original-page visual features by using source-side native format cues."""

import hashlib
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from pypdf import PdfReader

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import prepare as pdf
from demo.library_transfer.published_pdf import search
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.visual_index import prepare

OUT = study.RECORDS / "visual-selective-index"
HERE = Path(__file__).parent
COLLECTIONS = ("pdf", "scan")
POLICIES = ("sparse", "sparseImage")


def all_pages():
    return [p for c in COLLECTIONS for p in study.read(prepare.OUT / c / "pages.json")]


def image_areas(pdf_path, pages):
    with pdf_path.open("rb") as stream:
        media = [
            abs(float(p.cropbox.width * p.cropbox.height)) * float(p.user_unit) ** 2 for p in PdfReader(stream).pages
        ]
    assert len(media) == pages and min(media) > 0
    lookup = subprocess.run([search.tool("pdfimages"), "-list", str(pdf_path)], capture_output=True, check=True)
    areas = [0.0] * pages
    for line in lookup.stdout.decode().splitlines()[2:]:
        fields = line.split()
        if len(fields) < 15 or fields[2] != "image":
            continue
        # Last 4 fields are stable even for inline objects, which print a non-numeric object identifier.
        page, w, h = (int(fields[i]) for i in (0, 3, 4))
        xppi, yppi = map(float, fields[-4:-2])
        if xppi > 0 and yppi > 0:
            scale = w * h * 72.0**2 / (xppi * yppi * media[page - 1])
            areas[page - 1] = max(areas[page - 1], min(1.0, scale))
    return areas


def install():
    OUT.mkdir(exist_ok=True)
    deps = [HERE / n for n in ("protocol.md", "sources.py", "ranking.py")]
    for c in COLLECTIONS:
        deps.extend(prepare.OUT / c / n for n in ("pages.json", "ready.json", "encoding-complete.json"))
    deps.extend(prepare.OUT / "rankings" / "mixed" / n for n in ("text.json.gz", "candidate-lock.json"))
    deps.append(pdf.OUT / "selection.json")
    study.write_once(OUT / "freeze.json", {str(p.relative_to(study.ROOT)): study.filehash(p) for p in deps})
    pages = all_pages()
    cost, native = [], {}
    for f in study.read(pdf.OUT / "selection.json")["files"]:
        file = f["name"]
        path = search.ROOT / file
        assert pdf.blob(path.read_bytes()) == f["blob"]
        start = perf_counter()
        proc = subprocess.run(
            [search.tool("pdftotext"), "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, check=True
        )
        raw = proc.stdout.decode().split("\f")
        if raw and not raw[-1].strip():
            raw.pop()
        counts = [tokens(t.strip()) for t in raw]
        text_ms = (perf_counter() - start) * 1000
        assert raw == search.read_pages(file)
        start = perf_counter()
        areas = image_areas(path, len(raw))
        image_ms = (perf_counter() - start) * 1000
        native[file] = list(zip(counts, areas, strict=True))
        cost.append(dict(file=file, nativeTextMs=text_ms, embeddedImageListMs=image_ms))
    source_rows = []
    for p in pages:
        assert study.filehash(Path(p["image"])) == p["imageSHA256"]
        raster = p["collection"] == "scan"
        if raster:
            assert Path(p["image"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        count, area = (0, 1.0) if raster else native[p["file"]][p["page"] - 1]
        receipt = study.read(prepare.OUT / p["collection"] / "encoding" / ("p-" + p["id"] + ".json"))
        assert receipt["source"] == p["imageSHA256"] and receipt["id"] == p["id"]
        source_rows.append(
            dict(
                id=p["id"],
                collection=p["collection"],
                panel=p["panel"],
                nativeTokens=count,
                maxImageFraction=area,
                sparse=count < 20,
                sparseImage=count < 20 or area >= 0.25,
                patchVectors=receipt["shape"][0],
                encodingSeconds=receipt["encodeSeconds"],
            )
        )
    study.write_once(OUT / "features.json", source_rows)
    if not (OUT / "cue-timing.json").exists():
        study.qc.save(OUT / "cue-timing.json", cost)
    masks = {"ordinary": [], "full": list(range(len(pages)))}
    for policy in POLICIES:
        actual = [i for i, r in enumerate(source_rows) if r[policy]]
        masks[policy] = actual
        for kind in ("global", "format"):
            bins = defaultdict(list)

            def group(i, kind=kind):
                r = source_rows[i]
                return (r["patchVectors"], r["collection"] if kind == "format" else "")

            for i in range(len(pages)):
                bins[group(i)].append(i)
            counts = Counter(map(group, actual))
            for seed in range(5):

                def key(i, seed=seed):
                    return hashlib.sha256(f"library-visual-selection-v1/{seed}/{pages[i]['id']}".encode()).digest()

                selected = sorted(i for g, bucket in bins.items() for i in sorted(bucket, key=key)[: counts[g]])
                assert Counter(map(group, selected)) == counts
                masks[f"{policy}-{kind}-{seed}"] = selected
    study.write_once(OUT / "subsets.json", masks)
    print({p: len(masks[p]) for p in POLICIES}, flush=True)
