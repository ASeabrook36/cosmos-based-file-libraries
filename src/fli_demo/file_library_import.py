"""Build one local MCP library from a directory of Markdown, Word and Excel originals."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile

from openpyxl import load_workbook

from .native_source import import_library, sha
from .native_source_audit import audit as audit_office
from .section_discovery import load_sections
from .worksheet_grid import DECLARED, project

SCHEMA = "fli.local-source-library.v1"


def declared_grid(source):
    book = load_workbook(source, read_only=True)
    try:
        for sheet in book.worksheets:
            rows = sheet.iter_rows(min_row=1, max_row=12, min_col=1, max_col=12, values_only=True)
            for row in rows:
                present = [v for v in row if v is not None]
                if not present:
                    continue
                if len(present) > 1:
                    break
                if isinstance(present[0], str) and DECLARED.search(present[0]):
                    return True
        return False
    finally:
        book.close()


def originals(folder):
    if not folder.is_dir():
        raise ValueError("Originals must be a directory")
    items = sorted(f for f in folder.iterdir() if f.name != ".DS_Store")
    bad = [
        f.name for f in items if f.is_symlink() or not f.is_file() or f.suffix.lower() not in {".md", ".docx", ".xlsx"}
    ]
    if bad:
        raise ValueError("Unsupported source entries: " + ", ".join(bad))
    if not items:
        raise ValueError("No supported originals")
    return items


def verify(source_dir, output):
    manifest = json.loads((output / "provenance/library.json").read_bytes())
    if manifest["schema"] != SCHEMA:
        raise ValueError("Unknown source library format")
    source_files = {p.name: p for p in originals(source_dir)}
    if set(source_files) != set(manifest["originals"]):
        raise ValueError("Source directory differs from the manifest")
    if set(manifest["snapshots"]) != {f.name for f in (output / "corpus").iterdir()}:
        raise ValueError("Corpus inventory differs from the manifest")
    for name, record in manifest["originals"].items():
        if sha(source_files[name].read_bytes()) != record["sha256"]:
            raise ValueError("Original changed: " + name)
    for name, record in manifest["snapshots"].items():
        if sha((output / "corpus" / name).read_bytes()) != record["sha256"]:
            raise ValueError("Snapshot changed: " + name)
        if "map" in record and sha((output / "provenance" / record["map"]).read_bytes()) != record["mapSHA256"]:
            raise ValueError("Native coordinate map changed: " + name)
        if record["kind"] == "merged-worksheet":
            projected, grid = project(source_files[record["source"]])
            if projected != (output / "corpus" / name).read_text() or grid != json.loads(
                (output / "provenance" / record["map"]).read_bytes()
            ):
                raise ValueError("Merged worksheet differs from the native source: " + name)
    office = output / "provenance/manifest.json"
    if office.is_file():
        if sha(office.read_bytes()) != manifest.get("nativeManifestSHA256"):
            raise ValueError("Changed native Office manifest")
        # The Office verifier checks exactly the flat-native subset in its own published manifest.
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / "originals"
            subset = Path(tmp) / "library"
            staged.mkdir()
            (subset / "corpus").mkdir(parents=True)
            (subset / "provenance").mkdir()
            raw = json.loads(office.read_bytes())
            shutil.copyfile(office, subset / "provenance/manifest.json")
            for name in raw["originals"]:
                shutil.copyfile(source_files[name], staged / name)
            for name in raw["snapshots"]:
                shutil.copyfile(output / "corpus" / name, subset / "corpus" / name)
                sidecar = name + ".json.gz"
                shutil.copyfile(output / "provenance" / sidecar, subset / "provenance" / sidecar)
            audit_office(staged, subset)
    elif "nativeManifestSHA256" in manifest:
        raise ValueError("Missing flat Office manifest")
    return manifest


def build(source_dir, output):
    source_dir, output = source_dir.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(source_dir):
        raise ValueError("Choose a new output directory outside the source directory")
    items = originals(source_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".file-library-") as private:
        work = Path(private)
        staged, flat, published = work / "input", work / "flat", work / "published"
        staged.mkdir()
        flat.mkdir()
        manifest = {"schema": SCHEMA, "originals": {}, "snapshots": {}}
        remaining = []
        for item in items:
            snap = staged / item.name
            shutil.copyfile(item, snap)
            data = snap.read_bytes()
            kind = snap.suffix.lower()
            try:
                if kind == ".xlsx" and declared_grid(snap):
                    kind = "merged-worksheet"
            except (ValueError, BadZipFile, KeyError) as exc:
                raise ValueError(f"{item.name}: {exc}") from exc
            manifest["originals"][item.name] = {"sha256": sha(data), "bytes": len(data), "kind": kind}
            if kind in (".docx", ".xlsx"):
                snap.rename(flat / item.name)
            else:
                remaining.append((snap, kind))
        if any(flat.iterdir()):
            raw = import_library(flat, published)
            manifest["nativeManifestSHA256"] = sha((published / "provenance/manifest.json").read_bytes())
            for name, record in raw["snapshots"].items():
                manifest["snapshots"][name] = {**record, "map": name + ".json.gz"}
        corpus, maps = published / "corpus", published / "provenance"
        corpus.mkdir(parents=True, exist_ok=True)
        maps.mkdir(exist_ok=True)
        # A real Markdown document may have the same name as an Office projection.
        for p, kind in sorted(remaining, key=lambda item: item[1] == ".md"):
            name = quote(p.name, safe=".-_") + (".md" if kind == "merged-worksheet" else "")
            if (corpus / name).exists():
                name = "original-" + sha(p.name.encode())[:16] + "-" + name
            if (corpus / name).exists():
                raise ValueError("Two sources resolve to the same citation identity")
            record = {"kind": kind, "source": p.name}
            if kind == "merged-worksheet":
                text, profile = project(p)
                content = text.encode()
                mapped = name + ".grid.json"
                sidecar = (json.dumps(profile, ensure_ascii=False, indent=2) + "\n").encode()
                (maps / mapped).write_bytes(sidecar)
                record.update(map=mapped, mapSHA256=sha(sidecar))
            else:
                content = p.read_bytes()
                content.decode("utf-8")
            (corpus / name).write_bytes(content)
            manifest["snapshots"][name] = {**record, "sha256": sha(content)}
        if not load_sections(corpus):
            raise ValueError("No citable source sections")
        (maps / "library.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        if output.exists():
            raise FileExistsError(output)
        os.rename(published, output)
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("originals", type=Path)
    p.add_argument("library", type=Path)
    p.add_argument("--verify", action="store_true", help="Verify an existing library against the original files")
    args = p.parse_args()
    try:
        manifest = (verify if args.verify else build)(args.originals, args.library)
        print(f"{len(manifest['originals'])} originals, {len(manifest['snapshots'])} citable snapshots")
    except (ValueError, OSError, BadZipFile) as exc:
        p.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
