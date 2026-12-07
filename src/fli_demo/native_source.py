"""Import flat native Office sources into a line-citable local Markdown library."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile

from fli_demo.native_source_excel import worksheet_snapshots
from fli_demo.native_source_word import word_snapshot


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packed(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def load_map(library, filename):
    if Path(filename).name != filename:
        raise ValueError("Pass a snapshot filename")
    with gzip.open(library / "provenance" / (filename + ".json.gz"), "rt", encoding="utf-8") as stream:
        return json.load(stream)


def locate(receipt, start, end=None, column=None):
    """Resolve one-based snapshot lines and optional native column number to original coordinates."""
    from openpyxl.utils import get_column_letter

    end = start if end is None else end
    if column is not None and (type(column) is not int or column < 1):
        raise ValueError("Native columns are one-based")
    if start < 1 or end < start or end > receipt["lineCount"]:
        raise ValueError("Requested range is outside the snapshot")
    origin = {"file": receipt["file"], "sha256": receipt["sourceSHA256"]}
    results = []
    if receipt["kind"] == "worksheet":
        origin["sheet"] = receipt["sheet"]
        for first, last, row, left, right, role, profile in receipt["ranges"]:
            a, b = max(start, first), min(end, last)
            if a > b or (column is not None and not left <= column <= right):
                continue
            one, two = (left, right) if column is None else (column, column)
            source_range = f"{get_column_letter(one)}{row + a - first}:{get_column_letter(two)}{row + b - first}"
            result = {**origin, "lines": [a, b], "range": source_range, "role": role}
            if column is not None:
                type_id = receipt["rowProfiles"][profile][column - left]
                result["cellType"] = receipt["cellTypes"][type_id]
            results.append(result)
    else:
        for item in receipt["lines"]:
            if not start <= item["line"] <= end:
                continue
            result = {**origin, **item}
            if column is not None:
                if "cells" not in item or not 1 <= column <= len(item["cells"]):
                    continue
                result["cells"] = [item["cells"][column - 1]]
            results.append(result)
    return results


def import_library(originals: Path, output: Path, selection=None):
    """Publish an entire fresh library atomically. Originals remain the byte-level record."""
    originals, output = originals.resolve(), output.resolve()
    if not originals.is_dir() or output.is_relative_to(originals):
        raise ValueError("Source must be a directory, with output outside it")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    files = sorted(originals.iterdir())
    if not files:
        raise ValueError("Source directory is empty")
    unsupported = [
        p.name for p in files if not p.is_file() or p.is_symlink() or p.suffix.lower() not in {".xlsx", ".docx"}
    ]
    if unsupported:
        raise ValueError("Directory must contain only flat .xlsx and .docx originals: " + ", ".join(unsupported))
    selection = {} if selection is None else selection
    if not isinstance(selection, dict) or set(selection) - {p.name for p in files if p.suffix.lower() == ".xlsx"}:
        raise ValueError("Selection references an unknown workbook or is malformed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".native-") as temp:
        stage = Path(temp) / "library"
        corpus, maps = stage / "corpus", stage / "provenance"
        corpus.mkdir(parents=True)
        maps.mkdir()
        manifest = {"schema": "fli.native-library.v1", "originals": {}, "snapshots": {}}
        for path in files:
            raw = path.read_bytes()
            original_hash = sha(raw)
            manifest["originals"][path.name] = {"sha256": original_hash, "bytes": len(raw)}
            try:
                sources = (
                    worksheet_snapshots(raw, selection.get(path.name, {}))
                    if path.suffix.lower() == ".xlsx"
                    else [("", *word_snapshot(raw))]
                )
                for suffix, lines, receipt in sources:
                    name = quote(path.name, safe=".-_") + suffix + ".md"
                    content = ("\n".join(lines) + "\n").encode()
                    receipt.update(
                        file=path.name,
                        sourceSHA256=original_hash,
                        snapshot=name,
                        snapshotSHA256=sha(content),
                        lineCount=len(lines),
                    )
                    archive = gzip.compress(packed(receipt), compresslevel=6, mtime=0)
                    (corpus / name).write_bytes(content)
                    (maps / (name + ".json.gz")).write_bytes(archive)
                    manifest["snapshots"][name] = {
                        "source": path.name,
                        "kind": receipt["kind"],
                        "lines": len(lines),
                        "sha256": sha(content),
                        "mapSHA256": sha(archive),
                        **{k: receipt[k] for k in ("sheet", "availableRows", "selectedRows") if k in receipt},
                    }
            except (ValueError, KeyError, BadZipFile) as exc:
                raise ValueError(f"{path.name}: {exc}") from exc
        (maps / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        os.rename(stage, output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--selection", type=Path, help="JSON of workbook -> sheet -> list of native data row numbers")
    args = parser.parse_args()
    try:
        selection = json.loads(args.selection.read_text()) if args.selection else None
        manifest = import_library(args.originals, args.output, selection)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(
        f"Imported {len(manifest['originals'])} originals into {len(manifest['snapshots'])} snapshots in {args.output}"
    )


if __name__ == "__main__":
    main()
