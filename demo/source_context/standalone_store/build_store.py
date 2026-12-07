"""Build the shared-header demo from the six pinned Census originals and verify its distributable files."""

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from verify_store import ORIGINALS, find_books, require, sha, stamp, verify

from fli_demo.worksheet_store import WorksheetStore

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_SOURCES = (HERE.parent / "libraries/census/originals", HERE.parent / "public_census/earlier_editions/originals")


def build(path, books):
    store = WorksheetStore.create(path, "shared", "census")
    try:
        for name, book in sorted(books.items()):
            require(stamp(book)["sha256"] == ORIGINALS[name], "Unrecognized source bytes: " + name)
            store.publish(book)
        store.db.execute("PRAGMA page_size=4096")
        store.db.execute("VACUUM")
    finally:
        store.close()


def publish(path, data):
    if path.exists():
        require(path.read_bytes() == data, "Existing artifact differs; use a fresh destination: " + str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(data)
        tmp = Path(out.name)
    tmp.chmod(0o644)
    tmp.replace(path)


def distribution_check(root, db, receipt):
    """Run the real SQLite CLI and isolated Python on a newly extracted distribution, from an unrelated directory."""
    binary = shutil.which("sqlite3")
    if not binary:
        raise FileNotFoundError("A sqlite3 CLI with JSON functions is required to qualify the demo")
    zip_path = root / "store-only.zip"
    with ZipFile(zip_path, "w", ZIP_DEFLATED) as z:
        for name, source in (
            ("worksheet-cells.sqlite", db),
            ("south-dakota.sql", HERE / "south-dakota.sql"),
            ("verify_store.py", HERE / "verify_store.py"),
            ("README.md", HERE / "README.md"),
        ):
            z.write(source, "storage/" + name)
        z.writestr("storage/receipt.json", json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    extracted = root / "fresh extraction"
    with ZipFile(zip_path) as z:
        z.extractall(extracted)
    folder = extracted / "storage"
    neutral = root / "unrelated working directory"
    neutral.mkdir()
    result = subprocess.run(
        [binary, "-bail", "-readonly", "-json", str(folder / "worksheet-cells.sqlite")],
        cwd=neutral,
        input=(folder / "south-dakota.sql").read_bytes(),
        capture_output=True,
        check=True,
    )
    require(json.loads(result.stdout) == receipt["verifiedExport"]["example"], "Extracted SQL output differs")
    string_result = subprocess.run(
        [binary, "worksheet-cells.sqlite"],
        cwd=folder,
        input=(folder / "south-dakota.sql").read_bytes(),
        capture_output=True,
        check=True,
    )
    require(len(string_result.stdout.splitlines()) == 2, "Plain SQLite example did not return two cells")
    cmd = [sys.executable, "-I", "-S", str(folder / "verify_store.py"), "--verify"]
    out = subprocess.run(cmd, cwd=neutral, capture_output=True, check=True)
    require(b"P52 | 7984" in out.stdout and b"R52 | 48438" in out.stdout, "Portable checksum verifier failed")
    # Exercise a realistic stale-copy failure without modifying the qualified export.
    stale = root / "changed.sqlite"
    shutil.copyfile(db, stale)
    with sqlite3.connect(stale) as con:
        con.execute("UPDATE item SET digest=? WHERE id='active'", ("0" * 64,))
    rejected = subprocess.run(cmd + ["--database", str(stale)], cwd=neutral, capture_output=True)
    require(rejected.returncode != 0 and b"checksum" in rejected.stderr, "A stale database passed verification")
    return {
        "sqliteCLI": subprocess.check_output([binary, "--version"], text=True).strip(),
        "plainSQLiteTwoRows": True,
        "isolatedVerifierNoThirdParty": True,
        "copiedDatabaseCorruptionRejected": True,
        "canonicalSQLResultSHA256": sha(
            json.dumps(json.loads(result.stdout), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        ),
    }


def run(a):
    books = find_books(a.originals)
    with tempfile.TemporaryDirectory(prefix="fli-census-standalone-") as t:
        root = Path(t)
        first = root / "first.sqlite"
        second = root / "second.sqlite"
        build(first, books)
        build(second, dict(reversed(list(books.items()))))
        require(first.read_bytes() == second.read_bytes(), "Builds on the same SQLite version differed")
        result = verify(first, HERE / "south-dakota.sql", books)
        receipt = {
            "format": "fli.standalone-census-store.v1",
            "verifiedExport": result,
            "physicalSourceAudit": {
                "method": (
                    "Separate standard-library reader of original worksheet XML, original strings and native merges."
                ),
                "originalFiles": {name: stamp(p) for name, p in sorted(books.items())},
                "allRowsAndHeaderPathsMatched": True,
                "allGenerationsAndItemHashesMatched": True,
            },
            "build": {
                "sqliteLibraryVersion": sqlite3.sqlite_version,
                "sameVersionIndependentBuilds": 2,
                "storeImplementationSHA256": stamp(ROOT / "src/fli_demo/worksheet_store.py")["sha256"],
            },
            "providerCalls": 0,
            "azureSpendUSD": 0,
        }
        receipt["portableReplay"] = distribution_check(root, first, receipt)
        publish(a.database, first.read_bytes())
        publish(a.receipt, (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode())
        return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", type=Path, default=ROOT / "output/worksheet-cells.sqlite")
    p.add_argument("--receipt", type=Path, default=ROOT / "records/local-census-standalone-store-20261203.json")
    p.add_argument("--originals", nargs="+", type=Path, default=DEFAULT_SOURCES)
    a = p.parse_args()
    d = run(a)
    print(json.dumps(d["verifiedExport"]["database"]))
