"""Repeat PDF comparisons with a common offline OCR pass for pages missing searchable text."""

import argparse
import gzip
import json
import shutil
import subprocess
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import locations, native, prepare, search

OUT = study.RECORDS / "published-pdf-ocr"
EXECUTABLE = prepare.DATA / "mmlong-vision"
ORIGINAL_READ = search.read_pages


def recognize(name):
    pages = ORIGINAL_READ(name)
    folder = search.CACHE / study.qc.digest(name.encode())[:16] / "ocr"
    folder.mkdir(parents=True, exist_ok=True)
    for i, original in enumerate(pages):
        if tokens(original.strip()) >= 20:
            continue
        out = folder / f"{i + 1:05d}.json.gz"
        if not out.exists():
            start = perf_counter()
            stem = folder / f"{i + 1:05d}"
            inp = stem.with_suffix(".png")
            if not inp.exists():
                subprocess.run(
                    [
                        search.tool("pdftoppm"),
                        "-f",
                        str(i + 1),
                        "-l",
                        str(i + 1),
                        "-scale-to",
                        "1450",
                        "-singlefile",
                        "-png",
                        str(search.ROOT / name),
                        str(stem),
                    ],
                    stderr=subprocess.PIPE,
                    check=True,
                )
            result = subprocess.run([str(EXECUTABLE), str(inp)], capture_output=True, text=True, check=True)
            lines = json.loads(result.stdout)
            # The recognizer supplies printed text in its native reading order, with original coordinates retained.
            data = dict(
                page=i + 1,
                name=name,
                renderSHA256=study.filehash(inp),
                lines=lines,
                elapsedMs=1000 * (perf_counter() - start),
            )
            temp = out.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
            temp.replace(out)
        data = json.loads(gzip.decompress(out.read_bytes()))
        assert data["page"] == i + 1 and data["name"] == name
        ocr = "\n".join(s["text"] for s in data["lines"])
        if tokens(ocr.strip()) > tokens(original.strip()):
            pages[i] = ocr
    return pages


def freeze(panel):
    plan = dict(
        selection=study.filehash(prepare.OUT / "selection.json"),
        originalSearch=study.filehash(Path(search.__file__)),
        newControl=study.filehash(Path(__file__)),
        recognizer=study.filehash(Path(__file__).with_name("local_ocr.swift")),
        textLayerThreshold=20,
        renderLongestSide=1450,
        language="en-US",
        policy=(
            "Use local Apple Vision OCR only when the physical page has fewer than 20 native text tokens. "
            "Keep the text with more recognized tokens. Every arm gets exactly the same repaired text and "
            "original page images. Report the original text-only extraction trial as sensitivity and account "
            "for ingestion separately."
        ),
    )
    study.write_once(OUT / "ocr-protocol.json", plan)
    with patch.object(prepare, "OUT", OUT), patch.object(search, "read_pages", recognize):
        search.build(panel)


def run(panel, workers, live):
    original_root = study.root_for
    original_context = study.context
    original_session = study.native.session
    prior = original_root("published-pdf-" + panel.lower())
    dest = original_root("published-pdf-ocr-" + panel.lower())

    def find_stage(key):
        return dest if key == prior.name else original_root(key)

    def context(out, stage):
        return original_context(out, out.name)

    def reuse(path, prompt, schema, model, perform):
        src = prior / "sessions" / path
        target = dest / "sessions" / path
        if not (target / "receipt.json").exists() and (src / "receipt.json").exists():
            rec = study.read(src / "receipt.json")
            if (
                rec["model"] == model
                and rec["inputSHA256"] == study.qc.digest(prompt.encode())
                and rec["schemaSHA256"] == study.native.live.digest_obj(schema)
            ):
                target.mkdir(parents=True, exist_ok=True)
                for a in rec["attempts"]:
                    name = f"events-{a['n']}.jsonl.gz"
                    shutil.copyfile(src / name, target / name)
                study.write_once(target / "receipt.json", rec)
                study.write_once(
                    dest / "reused" / path / "lineage.json",
                    dict(stage=prior.name, path=path, originalHash=study.filehash(src / "receipt.json")),
                )
        return original_session(path, prompt, schema, model, perform)

    with ExitStack() as stack:
        for module, key, value in [
            (prepare, "OUT", OUT),
            (study, "root_for", find_stage),
            (study, "context", context),
            (study.native, "session", reuse),
        ]:
            stack.enter_context(patch.object(module, key, value))
        native.run(panel, workers, live)


def score():
    with patch.object(prepare, "OUT", OUT):
        locations.summarize()
    counts = Counter()
    for f in prepare.select():
        original = ORIGINAL_READ(f["name"])
        repaired = recognize(f["name"])
        folder = search.CACHE / study.qc.digest(f["name"].encode())[:16] / "ocr"
        counts["documents"] += 1
        counts["pages"] += len(original)
        counts["changedDocuments"] += original != repaired
        for a, b in zip(original, repaired, strict=True):
            counts["changedPages"] += a != b
            counts["originalTokens"] += tokens(a)
            counts["repairedTokens"] += tokens(b)
        for z in folder.glob("*.json.gz"):
            row = json.loads(gzip.decompress(z.read_bytes()))
            counts["pagesOCRAttempted"] += 1
            counts["renderAndOCRMilliseconds"] += round(row["elapsedMs"])
            counts["compressedOCRProjectionBytes"] += z.stat().st_size
    study.write_once(OUT / "ingestion-cost.json", dict(counts))
    print(counts, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["freeze", "native", "verify", "score"])
    cli.add_argument("panel", choices="AB", nargs="?")
    cli.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    args = cli.parse_args()
    if args.action == "freeze":
        freeze(args.panel)
    elif args.action == "score":
        score()
    else:
        run(args.panel, args.workers, args.action == "native")
