"""Reconstruct the evaluated library from four policy cohorts and nine native Office originals."""

import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

from fli_demo.file_library_import import build, verify
from fli_demo.native_source import sha

HERE = Path(__file__).resolve().parent
LIBRARIES = HERE / "libraries"


def prepare(originals, gsa):
    for cohort in ("main", "confirm", "reserve", "mixed"):
        library = LIBRARIES / cohort
        manifest = json.loads((library / "evaluation/manifest.json").read_bytes())
        for name, digest in manifest["documents"].items():
            copy_verified(library / "corpus" / name, originals, digest)
    government = LIBRARIES / "native-travel/provenance/sources.json"
    for name, record in json.loads(government.read_bytes())["files"].items():
        copy_verified(gsa / name, originals, record["sha256"])
    census = LIBRARIES / "census"
    for path in sorted((census / "originals").glob("*.xlsx")):
        sidecar = json.loads((census / "provenance" / (path.name + ".md.grid.json")).read_bytes())
        copy_verified(path, originals, sidecar["workbookSHA256"])


def copy_verified(source, destination, expected):
    if sha(source.read_bytes()) != expected:
        raise ValueError(f"Source digest differs for {source.name}")
    target = destination / source.name
    if target.exists():
        raise ValueError(f"Duplicate source filename {source.name}")
    shutil.copyfile(source, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gsa-originals", type=Path, required=True, help="Directory of the five pinned GSA sources")
    parser.add_argument("--output", type=Path, required=True, help="A new library directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        originals = Path(temporary)
        prepare(originals, args.gsa_originals)
        start = time.monotonic()
        manifest = build(originals, args.output)
        imported = time.monotonic()
        if verify(originals, args.output) != manifest:
            raise ValueError("Verified manifest differs")
        elapsed = time.monotonic() - imported
    print(
        json.dumps(
            {
                "originals": len(manifest["originals"]),
                "snapshots": len(manifest["snapshots"]),
                "manifestSHA256": sha((args.output / "provenance/library.json").read_bytes()),
                "sourceBytes": sum(row["bytes"] for row in manifest["originals"].values()),
                "libraryBytes": sum(path.stat().st_size for path in args.output.rglob("*") if path.is_file()),
                "buildSeconds": round(imported - start, 3),
                "verifySeconds": round(elapsed, 3),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
