"""Serve local original Office and text files with source-dependent reading choices and original coordinates."""

import argparse
import asyncio
import hashlib
import json
import re
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import quote
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from lxml.etree import XMLSyntaxError

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.service import STRING
from fli.extraction import extract
from fli_demo.native_source import locate
from fli_demo.native_source_excel import worksheet_snapshots
from fli_demo.native_source_word import word_snapshot
from fli_demo.section_mcp import serve
from fli_demo.worksheet_grid import project as worksheet_grid
from fli_demo.worksheet_store import printed

from .service import OPEN, CapabilityServer


def digest(data):
    return hashlib.sha256(data).hexdigest()


def documents(path, raw):
    ext = path.suffix.lower()
    if ext in (".md", ".markdown", ".txt"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return [], "Text could not be decoded as UTF-8"
        return [("", text.splitlines(), dict(kind="lines", allowStructure=ext != ".txt"))], None
    if ext in (".docx", ".xlsx"):
        try:
            if ext == ".xlsx":
                return list(worksheet_snapshots(raw, {})), None
            return [("", *word_snapshot(raw))], None
        except (ValueError, KeyError, BadZipFile, ParseError, XMLSyntaxError) as e:
            reason = str(e)
            if ext == ".xlsx":
                # Use the printed header declaration and original merged-cell coordinates.
                try:
                    with tempfile.TemporaryDirectory(prefix="library-grid-") as tmp:
                        pinned = Path(tmp) / path.name
                        pinned.write_bytes(raw)
                        projection, grid = worksheet_grid(pinned)
                    assert grid["workbookSHA256"] == digest(raw)
                    return [
                        ("", projection.splitlines(), dict(kind="declared-grid", grid=grid, allowStructure=False))
                    ], None
                except (ValueError, KeyError, BadZipFile, ParseError, XMLSyntaxError) as grid_error:
                    reason += " / " + str(grid_error)
    else:
        reason = "General text extraction"
    data = asyncio.run(extract(raw, filename=path.name, ocr=None))
    if data.outcome != "ok":
        return [], data.unsupported_reason or data.failure_reason or data.outcome
    lines = []
    parts = []
    for sec in data.sections:
        start = len(lines) + 1
        values = sec.text.splitlines()
        if not values:
            continue
        lines.extend(values)
        parts.append(dict(start=start, end=len(lines), location=sec.location or {}))
        lines.append("")
    return [("", lines, dict(kind="extracted", parts=parts, allowStructure=False))], reason


def project(root, corpus, *, files=None):
    info = {}
    status = {}
    for path in sorted(root.rglob("*")):
        if files is not None and path.relative_to(root).as_posix() not in files:
            continue
        if path.is_symlink():
            raise ValueError("Expected a local source directory without symlinks")
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        rev = digest(raw)
        views, reason = documents(path, raw)
        units = []
        for suffix, lines, record in views:
            if not any(line.strip() for line in lines):
                continue
            name = quote(relative, safe=".-_") + suffix + ".md"
            if name in info:
                raise ValueError("Duplicate projected source name")
            (corpus / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
            info[name] = dict(**record, file=relative, sourceSHA256=rev, lineCount=len(lines))
            units.append(name)
        status[relative] = dict(revision=rev, views=units, projection=reason or "native")
    return info, status


def native_ranges(record, ranges):
    if record["kind"] in ("word", "worksheet"):
        return [loc for a, b in ranges for loc in locate(record, a, b)]
    if record["kind"] == "declared-grid":
        return [dict(file=record["file"], sheet=record["grid"]["worksheet"], rows=[a, b]) for a, b in ranges]
    if record["kind"] == "lines":
        return [dict(file=record["file"], lines=[a, b]) for a, b in ranges]
    return [
        dict(file=record["file"], location=p["location"], projectionLines=[max(p["start"], a), min(b, p["end"])])
        for a, b in ranges
        for p in record["parts"]
        if p["start"] <= b and p["end"] >= a
    ]


class OriginalServer(CapabilityServer):
    def __init__(self, lib, corpus, originals, metadata):
        self.originals = originals
        self.metadata = metadata
        super().__init__(lib, corpus)
        if any(rec["kind"] == "declared-grid" for rec in metadata.values()):
            self.tools["open_worksheet_cell"] = (
                "Open a worksheet cell with its row label, ordered headers and available title and date. "
                "Use the projected document and revision from a hit that advertises worksheetCell.",
                {"document": STRING, "revision": STRING, "cell": STRING},
                ["document", "revision", "cell"],
            )

    def _current(self, doc, revision):
        check = super()._current(doc, revision)
        rec = self.metadata[doc]
        path = self.originals / rec["file"]
        if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != rec["sourceSHA256"]:
            raise ValueError("Original changed after ingestion")
        return check

    def _view(self, packet):
        result = super()._view(packet)
        for h in result["hits"]:
            rec = self.metadata[h["document"]]
            h["original"] = dict(file=rec["file"], revision=rec["sourceSHA256"])
            h["nativeLocations"] = native_ranges(rec, [(h["startLine"], h["endLine"])])
            if rec["kind"] == "declared-grid":
                grid = rec["grid"]
                rows = [n for n in range(h["startLine"], h["endLine"] + 1) if str(n) in grid["rowLabels"]]
                if rows:
                    h["worksheetCell"] = dict(tool="open_worksheet_cell", sheet=grid["worksheet"], rows=rows)
            if not rec.get("allowStructure", True):
                h["offers"] = [o for o in h["offers"] if o["kind"] == "nearby"]
        return result

    def call(self, name, args):
        if name == "open_worksheet_cell":
            if (
                not isinstance(args, dict)
                or args.keys() != {"document", "revision", "cell"}
                or any(type(v) is not str for v in args.values())
            ):
                raise ValueError("Expected a document, revision and physical cell")
            doc = args["document"]
            self._current(doc, args["revision"])
            rec = self.metadata[doc]
            if rec["kind"] != "declared-grid" or not (
                match := re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", args["cell"])
            ):
                raise ValueError("Expected an original worksheet data address")
            grid = rec["grid"]
            col, row = match.groups()
            if row not in grid["rowLabels"] or col not in grid["columnPaths"] or col == grid["keyColumn"]:
                raise ValueError("Address is outside the verified data columns and rows")
            lines = self.maps[doc].lines
            values = printed(lines[int(row) - 1])
            if args["cell"] not in values:
                raise ValueError("Cell contains no printed value")
            a, b = grid["headerRows"]
            headers = {k: v for n in range(a, b + 1) for k, v in printed(lines[n - 1]).items()}
            key = grid["keyColumn"] + row
            return dict(
                original=rec["file"],
                sourceRevision=rec["sourceSHA256"],
                sheet=grid["worksheet"],
                value={args["cell"]: values[args["cell"]]},
                rowLabel={key: values[key]},
                headers=[{k: headers[k]} for k in grid["columnPaths"][col]],
                context=[printed(lines[n - 1]) for n in [*grid["titleRows"], *grid["dateRows"]]],
            )
        result = super().call(name, args)
        if name == OPEN:
            doc = args["document"]
            rec = self.metadata[doc]
            if not rec.get("allowStructure", True) and self.maps[doc].regions[args["handle"]].kind != "nearby":
                raise ValueError("Only a text opening is available in this source")
            result["original"] = dict(file=rec["file"], revision=rec["sourceSHA256"])
            result["nativeLocations"] = native_ranges(rec, result["ranges"])
        return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    args = cli.parse_args()
    root = args.originals.resolve()
    if not root.is_dir():
        raise ValueError("Original directory does not exist")
    with tempfile.TemporaryDirectory(prefix="library-source-regions-") as tmp, ExitStack() as cleanup:
        corpus = Path(tmp)
        meta, status = project(root, corpus)
        print(json.dumps({"ingestion": status}, ensure_ascii=False), file=sys.stderr)
        if not meta:
            raise ValueError("No readable text in this library")
        enc = cleanup.enter_context(DenseEncoder(args.cache))
        lib = ScopedLibrary(corpus, enc, {})
        cleanup.callback(lib.close)
        server = OriginalServer(lib, corpus, root, meta)
        cleanup.callback(server.close)
        serve(server)


if __name__ == "__main__":
    main()
