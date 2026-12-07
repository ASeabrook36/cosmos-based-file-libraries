"""Rebuild the bundled two-series example from the verified public VersionQA-Legal release."""

import argparse
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path

from .service import digest

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = Path(__file__).with_name("example")
RECORDS = ROOT / "records/library-transfer-20261206/versioned-library/Legal"
UPSTREAM = "6490cd770a69ddb451fed57a7cddf8ada9824f16"
SELECTED = {"finance_act_2003__part_1", "finance_act_2003__schedule_10_part_1"}
NOTE = "Example reading note\n\nA colleague can find this standalone file using ordinary passage search.\n"


def build(original_release, target, full=False):
    if full and target.resolve() == EXAMPLE.resolve():
        raise ValueError("Use a separate output directory for the full public collection")
    check = json.loads((RECORDS / "lock.json").read_text())
    manifest = (RECORDS / "documents.json").read_bytes()
    assert check["revision"] == UPSTREAM and digest(manifest) == check["source"]
    groups = defaultdict(list)
    for record in json.loads(manifest):
        if not full and record["series"] not in SELECTED:
            continue
        file = record["path"]
        raw = subprocess.check_output(["git", "-C", str(original_release), "show", f"{UPSTREAM}:{file}"])
        assert hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == record["blob"]
        path = target / "originals" / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        h = raw.decode().splitlines()[:4]
        title = record["title"]
        version = record["version"]
        assert h[0] == "# " + title and h[3] == "Version: " + version
        assert h[2].startswith("Source: https://www.legislation.gov.uk/") and h[2].endswith("/" + version)
        uri = h[2].removeprefix("Source: ")
        groups[record["series"], title, uri.removesuffix("/" + version)].append(
            dict(
                id=version,
                document=file,
                versionLabel=version,
                sourceEditionDate=version,
                observedAt=None,
                sourceURI=uri,
                sha256=digest(raw),
                headerLines=[1, 4],
            )
        )
    if full:
        assert len(groups) == 96 and sum(map(len, groups.values())) == 355
    else:
        assert len(groups) == 2 and all(len(records) == 4 for records in groups.values())
    series = [
        dict(id=k, title=title, canonicalSource=canon, revisions=sorted(records, key=lambda r: r["id"]))
        for (k, title, canon), records in sorted(groups.items())
    ]
    data = dict(
        schema=1,
        libraryId="versionqa-legal" if full else "finance-act-demo",
        connectorId="VersionRAG/VersionQA-Legal",
        release=UPSTREAM,
        series=series,
    )
    (target / "originals" / "reading-note.txt").write_text(NOTE, encoding="utf-8")
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (target / "connector.json").write_bytes(raw)
    (target / "connector.sha256").write_text(digest(raw) + "\n", encoding="ascii")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original_release", type=Path)
    cli.add_argument("--output", type=Path, default=EXAMPLE)
    cli.add_argument("--full", action="store_true", help="Export all 355 original files, under a separate output")
    args = cli.parse_args()
    build(args.original_release, args.output, args.full)
