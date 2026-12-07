"""Lock untouched native sheet IDs and exact bytes without consulting any cell annotations."""

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

from demo.library_transfer.workspace_build.intake import RECORDS, digest, wire

CACHE = Path("/private/tmp/library-public-bench")
ARCHIVE = CACHE / "statsheets-v1.1.0.zip"
TREE = CACHE / "statsheets-tree.json"
OUT = RECORDS / "merged-headers"
HERE = Path(__file__).parent
SOURCE = (
    "https://github.com/AntoineGauquier/Structured-Prediction-for-Scalable-Spreadsheet-Table-Understanding/tree/v1.1.0"
)


def run():
    tree = json.loads(TREE.read_bytes())
    assert tree["sha"] == "732f33cf254f2fd14bbdb3a8603a0c9625e2b63f" and not tree["truncated"]
    source = {x["path"]: x for x in tree["tree"]}
    with zipfile.ZipFile(ARCHIVE) as z:
        base = z.namelist()[0] + "dataset/"
        data = z.read(base + "manifest.csv")
        rr = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        eligible = [
            r
            for r in rr
            if Path(r["file_path"]).suffix.lower() == ".xlsx"
            and source["dataset/" + r["file_path"]]["size"] <= 3 * 1024**2
        ]
        ranked = sorted(eligible, key=lambda r: digest(("stat-sheets-merge-v1/" + r["uuid"]).encode()))
        seen = set()
        counts = Counter()
        panels = {}
        for row in ranked:
            issuer = row["source"]
            blob = source["dataset/" + row["file_path"]]["sha"]
            if blob in seen or counts[issuer] >= 12:
                continue
            data = z.read(base + row["file_path"])
            assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == blob
            panel = "AB"[counts[issuer] % 2]
            counts[issuer] += 1
            seen.add(blob)
            panels.setdefault(panel, []).append(dict(row, revision=digest(data), bytes=len(data), blob=blob))
    result = dict(
        source=SOURCE,
        releaseDOI="10.5281/zenodo.21975228",
        archiveSHA=digest(ARCHIVE.read_bytes()),
        sourceTreeSHA=tree["sha"],
        manifestRows=len(rr),
        eligible=len(eligible),
        uniqueSelected=len(seen),
        byPublisher=dict(counts),
        panels=panels,
        policyLock={
            p: digest((HERE / p).read_bytes()) for p in ["policy.py", "test_policy.py", "protocol.md", "selection.py"]
        },
    )
    (OUT / "selection.json").write_bytes(wire(result))
    print(result["manifestRows"], result["eligible"], result["uniqueSelected"], counts)


if __name__ == "__main__":
    run()
