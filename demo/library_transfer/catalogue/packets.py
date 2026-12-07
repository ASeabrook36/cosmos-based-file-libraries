"""Check catalogue provenance, then retrieve from the sealed index using neutral questions."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def validate(corpus, ingest):
    manifest = read(ingest / "design.json")["sourceSHA256"]
    actual = {
        p.relative_to(corpus).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in corpus.rglob("*")
        if p.suffix.lower() in {".md", ".txt", ".markdown"}
    }
    if actual != manifest:
        raise ValueError("Catalogue was compiled for a different revision of this library")
    records = read(ingest / "records.json")
    for row in records:
        if not row["source_sha256"] or actual.get(row["document"]) != row["source_sha256"]:
            raise ValueError("Catalogue pointer does not identify the indexed revision")
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("corpus", "ingest", "questions", "output", "stats"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    print("Verified", validate(args.corpus, args.ingest), "source pointers", flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.reader",
            "--corpus",
            str(args.corpus),
            "--aliases",
            str(args.ingest / "records.json"),
            "--questions",
            str(args.questions),
            "--output",
            str(args.output),
            "--stats",
            str(args.stats),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
