"""Summarize verified original coverage and index size/cost for the three raw transfer personas."""

import argparse
import json
from collections import Counter

from demo.library_transfer.eval import study

from .build import INPUTS, OUT, PANELS


def source_shapes():
    families = {
        "lines or paragraphs": {"line", "paragraph"},
        "table cells": {"cell"},
        "named fields": {"key", "value"},
        "code": {"code"},
        "chart or drawing text": {"chart_text", "drawing_text"},
    }
    revisions = {}
    inputs = {}
    for panel in PANELS:
        path = OUT / panel / "intake/complete.json"
        inputs[panel] = study.filehash(path)
        for f in study.read(path)["files"]:
            kinds = set(f["kinds"])
            recognized = sorted(name for name, members in families.items() if kinds & members)
            shape = (f["format"], recognized, "table_header" in kinds)
            if revisions.setdefault(f["revision"], shape) != shape:
                raise ValueError("Identical source bytes produced different region families")

    def counts(rows):
        rows = list(rows)
        return dict(
            revisions=len(rows),
            multipleFamilies=sum(len(shapes) >= 2 for _, shapes, _ in rows),
            textAndCells=sum({"lines or paragraphs", "table cells"}.issubset(shapes) for _, shapes, _ in rows),
            cellsAndDrawingText=sum({"table cells", "chart or drawing text"}.issubset(shapes) for _, shapes, _ in rows),
            recognizedTableHeader=sum(h for _, _, h in rows),
            noListedBodyFamily=sum(not shapes for _, shapes, _ in rows),
        )

    by_format = {
        fmt: counts(r for r in revisions.values() if r[0] == fmt) for fmt in sorted({r[0] for r in revisions.values()})
    }
    result = dict(
        intake=inputs,
        families={k: sorted(v) for k, v in families.items()},
        all=counts(revisions.values()),
        byFormat=by_format,
    )
    study.write_once(OUT / "source-shapes.json", result)
    return result["all"]


def run():
    shapes = source_shapes()
    combined = Counter()
    by_format = {}
    panels = {}
    revisions = set()
    for panel in PANELS:
        source = json.loads((OUT / panel / "intake-audit.json").read_bytes())
        verified = json.loads((OUT / panel / "verified-index.json").read_bytes())
        identities = {f["sha256"] for f in json.loads((INPUTS / (panel + ".json")).read_bytes())["files"]}
        revisions.update(identities)
        n = source["files"]
        ext = source["coverage"]
        readable = sum(f.get("readable", 0) for f in ext.values())
        assert n == len(source["reopened"]) == verified["documents"]
        assert source["atoms"] == verified["actualCoverage"]["originalAtoms"]
        entry = dict(
            files=n,
            uniqueRevisions=len(identities),
            readable=readable,
            filenameOnly=n - readable,
            sourceBytes=source["originalBytes"],
            atoms=source["atoms"],
            edges=source["edges"],
            physicalPDFPages=ext.get("pdf", {}).get("physicalPages", 0),
            nativePDFPages=ext.get("pdf", {}).get("nativeTextPages", 0),
            ocrPDFPages=ext.get("pdf", {}).get("ocrRecognizedPages", 0),
            ocrPNGs=ext.get("png", {}).get("ocrRecognizedPages", 0),
            ocrLines=sum(f.get("ocrTextLines", 0) for f in ext.values()),
            indexBytes=verified["totalIndexBytes"],
            regions=verified["regionsReopened"],
            references=verified["counts"]["references"],
            smallWindows=verified["passage"]["190"]["vectors"],
            largeWindows=verified["passage"]["425"]["vectors"],
            indexSeconds=verified["indexSeconds"],
            intakeSeconds=source["extractSeconds"],
        )
        combined.update({k: v for k, v in entry.items() if k not in {"intakeSeconds", "indexSeconds"}})
        panels[panel] = entry
        for fmt, stats in ext.items():
            by_format.setdefault(fmt, Counter()).update(stats)
    combined["uniqueRevisions"] = len(revisions)
    (OUT / "source-build.json").write_text(
        json.dumps(dict(panels=panels, combined=dict(combined), formats=by_format), indent=2) + "\n"
    )
    lines = [
        "# Source coverage on the three untouched workspaces",
        "",
        f"The two readers share {combined['atoms']:,} verified source items from {combined['readable']} of {combined['files']} original file entries covering {len(revisions)} distinct revisions. The remaining {combined['filenameOnly']} originals stay in search through their filenames. Every item in both ordinary passage indexes and in the directory of structured regions was reopened at its original range.",
        "",
        "| Workspace | Files with content | Source items | 190-token passages | 425-token passages | Structured regions | Index MB | Index seconds |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, e in panels.items():
        lines.append(
            f"| {name.replace('_', ' ')} | {e['readable']}/{e['files']} | {e['atoms']:,} | {e['smallWindows']:,} | {e['largeWindows']:,} | {e['regions']:,} | {e['indexBytes'] / 1e6:.1f} | {e['indexSeconds']:.1f} |"
        )
    lines.extend(
        [
            "",
            f"Of {shapes['revisions']} distinct original revisions, {shapes['multipleFamilies']} produced at least "
            "two kinds of readable content among text, cells, named fields, code and chart or drawing text. "
            f"{shapes['textAndCells']} contained both text and table cells, and {shapes['cellsAndDrawingText']} "
            "contained both cells and chart or drawing text. These are objects recognized by the common ingestion "
            "pipeline. For example, PDF lines do not establish that a PDF contained no tables. "
            "[Counts for each source format](source-shapes.json)",
            "",
            f"Local Poppler page text and Tesseract OCR are a shared extension for both readers. The {combined['physicalPDFPages']:,} PDF pages include {combined['nativePDFPages']:,} with native text and {combined['ocrPDFPages']} recognized through an original rendered image. {combined['ocrPNGs']} of 14 standalone images returned nonempty OCR. An OCR citation includes original byte revision, physical page, rendered pixel digest and line bounding box. Reopening a box establishes its location. A source-only reviewer found one of six sampled lines exact, five partially correct, and one material substitution in a Chinese technical sentence. Two interface icons were mistaken for text. The common authoring-format parser, region indexing and 190/425-token rules were unchanged from the first two workspaces.",
            "",
            "Index times are local elapsed measurements. They include first-time local MiniLM inference, with a persistent per-text cache. Several builds and independent local work ran concurrently. They do not estimate hosted retrieval latency or paid serving cost. The exported index byte sizes exclude shared model weights, unindexed media, intermediate verification files and the shared embedding cache. The raw intake elapsed field excludes the original separately prepared PDF/OCR cache. The full cold OCR build time was not recorded. The held-out task-answer comparison runs separately.",
            "",
            "[Machine-readable format and source counts](source-build.json) · [Original file and coordinate audits](researcher/intake-audit.json) · [OCR fidelity audit](ocr-source-audit/)",
        ]
    )
    (OUT / "source-build.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--shapes-only", action="store_true")
    if cli.parse_args().shapes_only:
        print(source_shapes())
    else:
        run()
