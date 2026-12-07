"""Preserve private local evaluation receipts separately from the distributable demonstration."""

import argparse
import gzip
import hashlib
import io
import json
import os
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = "fli.private-local-replay.v1"
PRIVATE = [
    "intake",
    "runner/snapshot",
    "native-collision-mcp",
    "native-time-mcp",
    "native-iana-receipts",
    "native-transport",
    "native-guided-timeout-retry",
    "indexed-serial",
    "native-cell-choice",
    "native-historical-gsa",
    "earlier-census",
    "citations-v1",
    "public-author/upstream",
    "native-time/rebuilt-zic",
    "travel-transfer/originals",
    "flat-editions/originals",
    "flat-editions/library",
    "public-tables",
    "mixture/library",
    "mixture/import-receipt.json",
    "mixture/rebuild-receipt.json",
    "census/reader-before-questions.sha256",
    "frozen-early/review_packet_citations.py",
]
PROJECT = [
    "src/fli",
    "src/fli_demo",
    "scripts/native_library_session.py",
    "demo/section_discovery/evaluation",
    "demo/source_context",
    "pyproject.toml",
    "docs/automatic-source-context-20261203.md",
    "docs/local-context-accuracy-and-provenance-20261203.md",
]
ALLOWED = {
    ".py",
    ".md",
    ".json",
    ".jsonl",
    ".txt",
    ".xlsx",
    ".docx",
    ".csv",
    ".sha256",
    ".gz",
    ".css",
    ".html",
    ".js",
    ".cjs",
    ".toml",
    ".sh",
    ".sql",
}
DENIED_DIRS = {".git", ".codex", "quota", "public_rulebooks", "neutral", "__pycache__", ".venv", "node_modules"}
README = """These private materials contain model prompts, individual model outputs, source snapshots
and local evaluation receipts. Use the separate file-library-demo.zip when sharing the
user-facing comparison. Raw quota logs, credentials and stderr logs are excluded. Archived
scorecards preserve their original contents, including any embedded account usage summaries.

The project/ directory contains the run's source adapters, evaluators and public fixtures.
The work/ directory contains frozen jobs, native JSON-RPC event streams and judge receipts.
Read the protocols in project/demo/source_context. The project checkout supplies the normal
Python environment. For a native time replay the original compiler can be rebuilt using the
included official archives and the pinned compiler procedure. For a historical competition
rulebook use its publisher-backed reconstruction procedure in the main checkout.

file-manifest.json records the exact SHA-256 and length of every other archived file.
The archive verifier streams each member and rejects duplicate names or paths outside it.
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def selected(path, relative):
    return (
        path.is_file()
        and not path.is_symlink()
        and not any(p in DENIED_DIRS for p in relative.parts)
        and (path.name in {"LICENSE", "rebuilt-zic", "zic-replay-wrapper"} or path.suffix.lower() in ALLOWED)
        and not path.name.lower().startswith(("quota", "errors-", "stderr", "auth.", "credential", "session-token"))
    )


def files(work):
    entries = {}
    private = [*PRIVATE, *(p.name for p in work.iterdir() if p.is_dir() and p.name.endswith("-run"))]
    private.extend(p.name for p in work.glob("*cell*receipt*") if p.is_dir())
    project = [
        *PROJECT,
        *(str(p.relative_to(ROOT)) for p in (ROOT / "scripts").glob("ask_*library.py")),
        *(str(p.relative_to(ROOT)) for p in (ROOT / "scripts").glob("ask_*receipts.py")),
        *(
            str(p.relative_to(ROOT))
            for p in (ROOT / "records").glob("local-*-20261203.json")
            if "wca" not in p.name and "release-qualification" not in p.name
        ),
    ]
    for prefix, base, items in [("work", work, private), ("project", ROOT, project)]:
        for item in sorted(set(items)):
            source = base / item
            if source.is_symlink():
                raise ValueError("Unexpected link in replay inputs")
            candidates = source.rglob("*") if source.is_dir() else [source]
            for path in candidates:
                if selected(path, path.relative_to(base)):
                    entries[prefix + "/" + path.relative_to(base).as_posix()] = path
    return entries


def metadata(name, data, executable=False):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o700 if executable else 0o600
    info.mtime = 0
    return info


def verify(path):
    inventory = {}
    manifest = None
    with tarfile.open(path, "r|gz") as reader:
        for entry in reader:
            name = entry.name
            clean = PurePosixPath(name)
            if (
                not entry.isfile()
                or clean.is_absolute()
                or ".." in clean.parts
                or str(clean) != name
                or name in inventory
            ):
                raise ValueError("Invalid private archive entry")
            content = reader.extractfile(entry).read()
            if name == "file-manifest.json":
                if manifest is not None:
                    raise ValueError("Duplicate archive manifest")
                manifest = json.loads(content)
            else:
                inventory[name] = {"bytes": len(content), "sha256": digest(content)}
    if manifest is None or manifest["schema"] != SCHEMA or inventory != manifest["files"]:
        raise ValueError("Private evidence inventory differs")
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            sha.update(block)
    return {
        "schema": SCHEMA,
        "file": path.name,
        "files": len(inventory) + 1,
        "uncompressedEvidenceBytes": sum(i["bytes"] for i in inventory.values()),
        "archiveBytes": path.stat().st_size,
        "sha256": sha.hexdigest(),
    }


def build(work, target):
    entries = files(work)
    if not entries or "work/main-run/freeze.json" not in entries:
        raise ValueError("Supply the complete private work directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        destination = Path(tmp) / target.name
        with (
            destination.open("xb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=4, mtime=0) as gz,
            tarfile.open(fileobj=gz, mode="w|") as tar,
        ):
            inventory = {}

            def add(name, data, executable=False):
                tar.addfile(metadata(name, data, executable), io.BytesIO(data))
                inventory[name] = {"bytes": len(data), "sha256": digest(data)}

            add("PRIVATE-REPLAY.txt", README.encode())
            for name, p in sorted(entries.items()):
                add(name, p.read_bytes(), p.name in {"rebuilt-zic", "zic-replay-wrapper"})
            manifest = (
                json.dumps({"schema": SCHEMA, "files": inventory}, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode()
            tar.addfile(metadata("file-manifest.json", manifest), io.BytesIO(manifest))
        receipt = verify(destination)
        os.chmod(destination, 0o600)
        os.replace(destination, target)
    return receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--inventory", action="store_true")
    args = cli.parse_args()
    if not args.verify and not args.work:
        cli.error("Provide --work to select the original private evidence")
    if args.inventory:
        entries = files(args.work)
        result = {"files": len(entries), "bytes": sum(p.stat().st_size for p in entries.values())}
    else:
        result = verify(args.output) if args.verify else build(args.work, args.output)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
