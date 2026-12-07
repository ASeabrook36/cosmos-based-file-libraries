"""Compare literal passages with original structural evidence, or serve the same local library over MCP."""

import argparse
import gzip
import json
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from zipfile import BadZipFile

from openpyxl.utils import get_column_letter, range_boundaries

from fli_demo.file_library_import import build
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.named_table_scopes import NamedTableScopes
from fli_demo.native_source import locate, sha
from fli_demo.section_mcp import serve
from fli_demo.tabular_library_mcp import TabularServer


def checked_file(folder, name, expected):
    if not isinstance(name, str) or Path(name).name != name:
        raise ValueError("Invalid manifest filename")
    p = folder / name
    if p.is_symlink():
        raise ValueError(f"Unexpected linked manifest file: {name}")
    data = p.read_bytes()
    if sha(data) != expected:
        raise ValueError(f"Published source or coordinate map has changed: {name}")
    return data


def check_manifest(lib):
    corpus, provenance = lib / "corpus", lib / "provenance"
    published = provenance / "library.json"
    native = provenance / "manifest.json"
    if not published.is_file() and not native.is_file():
        items = [p for p in corpus.iterdir() if p.name != ".DS_Store"]
        if not items or any(p.is_symlink() or not p.is_file() or p.suffix != ".md" for p in items):
            raise ValueError("Expected only published Markdown snapshots under corpus/")
        return {}
    manifest = json.loads((published if published.is_file() else native).read_bytes())
    schema = "fli.local-source-library.v1" if published.is_file() else "fli.native-library.v1"
    if manifest.get("schema") != schema:
        raise ValueError("Unrecognized imported library manifest")
    records = manifest["snapshots"]
    if set(records) != {p.name for p in corpus.glob("*.md")}:
        raise ValueError("Published corpus inventory differs from its manifest")
    for name, record in records.items():
        checked_file(corpus, name, record["sha256"])
        if "mapSHA256" in record:
            checked_file(provenance, record.get("map", name + ".json.gz"), record["mapSHA256"])
    if "nativeManifestSHA256" in manifest:
        checked_file(provenance, "manifest.json", manifest["nativeManifestSHA256"])
    return records


@contextmanager
def library_at(folder):
    source = folder.resolve()
    if not source.is_dir():
        raise ValueError(f"Choose a directory of original files or an imported library: {folder}")
    if (source / "corpus").is_dir():
        yield source, check_manifest(source)
    elif source.name == "corpus" and (source.parent / "provenance").is_dir():
        yield source.parent, check_manifest(source.parent)
    else:
        with tempfile.TemporaryDirectory(prefix="fli-reader-") as temp:
            target = Path(temp) / "library"
            manifest = build(source, target)
            yield target, manifest["snapshots"]


def native_locations(lib, records, server):
    @cache
    def office(name):
        path = lib / "provenance" / (name + ".json.gz")
        return json.loads(gzip.decompress(path.read_bytes())) if path.is_file() else None

    def locations(row):
        name, first, last = row["document"], row["start_line"], row["end_line"]
        if server.grid and (g := server.grid.grids.get(name)):
            start, end = g["headerRows"]
            mapped = []
            for n in range(first, last + 1):
                cells = g["cellRanges"][n - 1]
                if not cells:
                    continue
                ranges = [range_boundaries(c) for c in cells]
                a = min(r[0] for r in ranges)
                b = max(r[2] for r in ranges)
                top = min(r[1] for r in ranges)
                bottom = max(r[3] for r in ranges)
                role = (
                    "title"
                    if n in g["titleRows"]
                    else "date"
                    if n in g["dateRows"]
                    else "header"
                    if start <= n <= end
                    else "data"
                    if str(n) in g["rowLabels"]
                    else "source"
                )
                mapped.append(
                    {
                        "file": g["workbook"],
                        "sheet": g["worksheet"],
                        "sha256": g["workbookSHA256"],
                        "role": role,
                        "lines": [n, n],
                        "range": f"{get_column_letter(a)}{top}:{get_column_letter(b)}{bottom}",
                        "cellRanges": cells,
                    }
                )
            return mapped
        if profile := office(name):
            if profile["snapshotSHA256"] != row["source_sha256"] or profile["snapshot"] != name:
                raise ValueError("Coordinate map does not belong to the delivered source")
            return locate(profile, first, last)
        return [
            {"file": records.get(name, {}).get("source", name), "sha256": row["source_sha256"], "lines": [first, last]}
        ]

    return locations


@contextmanager
def local_server(lib, store_path, library):
    if store_path is None:
        backend = TabularServer(lib / "corpus", "tabular")
    else:
        from fli_demo.stored_worksheet_reader import StoredWorksheetServer

        backend = StoredWorksheetServer(lib / "corpus", store_path, library)
    try:
        yield backend
    finally:
        backend.library.db.close()
        if backend.grid:
            backend.grid.db.close()
        if store_path is not None:
            backend.store.close()


def compare(lib, records, query, backend):
    plain = IndexedServer(lib / "corpus", "passages")
    try:
        passages = plain.call("search_passages", {"query": query})
    finally:
        plain.library.db.close()
    expanded = backend.call("search_passages", {"query": query})
    if expanded["sources"][: len(passages["sources"])] != passages["sources"]:
        raise ValueError("Structured search returned different original ranked passages")
    locations = native_locations(lib, records, backend)
    loc = {r["citation"]: locations(r) for r in expanded["sources"]}
    snippets = {}
    # A matching row/header can already be covered inside one longer ranked passage.
    # Locate its own physical row for the human-readable view without manufacturing a new source result.
    for ref in expanded.get("indexedRows", {}).get("rows", []):
        for key in ("rowCitation", "columnsCitation"):
            if key not in ref or ref[key] in snippets:
                continue
            name, lines = ref[key].rsplit(":L", 1)
            a, b = map(int, lines.split("-L"))
            source = next(
                (
                    r
                    for r in expanded["sources"]
                    if r["document"] == name and r["start_line"] <= a <= b <= r["end_line"]
                ),
                None,
            )
            if source is None:
                raise ValueError("A matching-row reference was outside the delivered evidence")
            if ref[key] not in loc:
                loc[ref[key]] = locations(backend.owners[name, a].evidence(a, b))
            snippets[ref[key]] = "\n".join(
                source["text"].splitlines()[a - source["start_line"] : b - source["start_line"] + 1]
            )
    return {
        "question": query,
        "tools": list(backend.tools),
        "passages": passages,
        "structured": expanded,
        "nativeLocations": loc,
        "matchingSourceText": snippets,
        "sampledWorksheets": {
            name: {"selectedRows": record["selectedRows"], "availableRows": record["availableRows"]}
            for name, record in records.items()
            if record.get("selectedRows") != record.get("availableRows")
        },
    }


def coordinate(x):
    if "sheet" in x:
        return f"{x['file']} / {x['sheet']}!{x['range']} ({x['role']})"
    if x.get("kind") == "tableRow":
        return f"{x['file']} / table {x['table']}, row {x['row']}"
    if "paragraph" in x:
        return f"{x['file']} / paragraph {x['paragraph']}"
    a, b = x["lines"]
    return f"{x['file']} / lines {a}–{b}"


def describe(items):
    coords = list(dict.fromkeys(coordinate(x) for x in items))
    return "; ".join(coords[:6]) + (f"; {len(coords) - 6} further locations in --json" if len(coords) > 6 else "")


def quantity(n, noun):
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def show_stored(evidence, cells):
    source = evidence["source"]
    print(f"\n{source['workbook']} / {source['worksheet']}")
    for context in evidence["context"]:
        print(context["role"].capitalize() + "  " + " | ".join(f"{ref} {v}" for ref, v in context["cells"].items()))
    for cell in cells:
        path = " > ".join(f"{r} {v}" for r, v in zip(cell["headerCells"], cell["headers"], strict=True))
        print(f"{cell['row']} · {cell['cell']} = {cell['value']} · {path} [{cell['citation']}]")
    print("Local point reads  " + ", ".join(f"{key} {n}" for key, n in evidence["pointReads"].items()))


def show(d):
    base = d["passages"]["sources"]
    rich = d["structured"]
    loc = d["nativeLocations"]

    def print_source(r):
        print(f"\n[{r['citation']}]")
        if native := describe(loc[r["citation"]]):
            print(native)
        print(r["text"].rstrip("\r\n"))

    extra = rich["sources"][len(base) :]
    print(d["question"])
    print("\nStructure-aware search")
    print(f"Retained {quantity(len(base), 'ranked range')}. Added {quantity(len(extra), 'original source range')}.")
    if info := rich.get("indexedRows"):
        label = str(info.get("kind", "")).replace("_", " ")
        matches = quantity(info["matchedRows"], "matching row")
        print(f"Automatic {label} lookup found {matches}. Included {info['includedRows']}.")
        shown = set()
        for entry in info.get("rows", []):
            for ref in (entry.get("columnsCitation"), entry["rowCitation"]):
                if ref and ref not in shown:
                    print(f"  [{ref}] {describe(loc[ref])}")
                    print("  " + d["matchingSourceText"][ref])
                    shown.add(ref)
        if more := info.get("readMore"):
            print("Additional rows can be requested through " + more["name"] + " " + json.dumps(more["arguments"]))
    if evidence := rich.get("storedWorksheet"):
        show_stored(evidence, evidence["cells"])
    for name, sample in d["sampledWorksheets"].items():
        print(f"{name} covers {sample['selectedRows']:,} of {sample['availableRows']:,} native data rows.")
    if extra:
        print("\nAdditional original evidence")
        for r in extra:
            print_source(r)
    print("\nPassage search")
    print(f"{quantity(len(base), 'ranked source range')}, also returned first in structure-aware search")
    for r in base:
        print_source(r)
    print("\nAvailable MCP tools: " + ", ".join(d["tools"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="Original-file directory, imported library root, or published corpus/")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("question", nargs="?", help="Print original passage search and the structural additions")
    mode.add_argument("--serve", action="store_true", help="Serve the structure-aware library over MCP stdio")
    mode.add_argument(
        "--client-config", action="store_true", help="Print an MCP configuration with this machine's paths"
    )
    p.add_argument(
        "--json", action="store_true", help="Print full search packets, citations and original coordinate maps"
    )
    mode.add_argument("--cells", type=json.loads, metavar="JSON", help="Read exact cells using read_worksheet_cells")
    p.add_argument("--worksheet-store", type=Path, help="Use a published local worksheet store for exact cells")
    p.add_argument("--worksheet-library", help="Expected store library ID; defaults to the selected folder name")
    a = p.parse_args()
    if a.json and not a.question and a.cells is None:
        p.error("--json requires a comparison question")
    if not a.folder.is_dir():
        p.error("Choose an existing directory of original files or an imported library")
    if (a.cells is not None or a.worksheet_library is not None) and a.worksheet_store is None:
        p.error("--cells and --worksheet-library require --worksheet-store")
    if a.worksheet_store is not None and not a.worksheet_store.is_file():
        p.error("Choose an existing worksheet store")
    folder = a.folder.resolve()
    library = a.worksheet_library or (folder.parent.name if folder.name in {"originals", "corpus"} else folder.name)
    store_args = (
        ["--worksheet-store", str(a.worksheet_store.resolve()), "--worksheet-library", library]
        if a.worksheet_store
        else []
    )
    try:
        if a.client_config:
            print(
                json.dumps(
                    {
                        "mcpServers": {
                            "file-library": {
                                "command": sys.executable,
                                "args": [str(Path(__file__).resolve()), str(folder), "--serve", *store_args],
                            }
                        }
                    },
                    indent=2,
                )
            )
            return
        with library_at(folder) as (lib, records), local_server(lib, a.worksheet_store, library) as backend:
            if a.serve:
                serve(NamedTableScopes(backend))
            elif a.cells is not None:
                packet = backend.call("read_worksheet_cells", a.cells)
                if a.json:
                    print(json.dumps(packet, ensure_ascii=False, indent=2))
                else:
                    row_count = quantity(packet["matchingRows"], "matching row")
                    print(f"{row_count}, {quantity(packet['matchingCells'], 'matching cell')}")
                    show_stored(packet["worksheetStore"], packet["cells"])
                    for row in packet["sources"]:
                        print(f"\n[{row['citation']}]\n{row['text'].rstrip()}")
                    if packet["nextOffset"] is not None:
                        revision = packet["worksheetStore"]["revision"]
                        print(f"Continue with offset {packet['nextOffset']} and revision {revision}.")
            else:
                d = compare(lib, records, a.question, backend)
                if a.json:
                    print(json.dumps(d, ensure_ascii=False, indent=2))
                else:
                    show(d)
    except (ValueError, OSError, KeyError, BadZipFile, sqlite3.Error) as e:
        p.exit(2, f"{e}\n")


if __name__ == "__main__":
    main()
