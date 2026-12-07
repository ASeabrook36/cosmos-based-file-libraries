"""Verify a small source-identity-selected sample of previously unused public QMSum training transcripts."""

import hashlib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.meeting.fetch import DOMAINS, REV

DATA = Path("/private/tmp/library-public-bench")
CACHE = DATA / "paragraph-transfer-meetings"
OUT = study.root_for("paragraph-transfer")
HERE = Path(__file__).resolve().parent


def h(value):
    return hashlib.sha256(("line-transfer-holdout-2026-12-06/" + value).encode()).hexdigest()


def select_meetings():
    tree = study.read(DATA / "qmsum-tree.json")
    assert tree["sha"] == REV and not tree["truncated"]
    prior = {Path(f["path"]).stem for f in study.read(DATA / "qmsum" / "manifest.json")["files"]}
    selected = []
    for domain in DOMAINS:
        pool = [
            r
            for r in tree["tree"]
            if r["path"].startswith(f"data/{domain}/train/")
            and r["path"].endswith(".json")
            and Path(r["path"]).stem not in prior
        ]
        for n, r in enumerate(sorted(pool, key=lambda f: h(f["path"]))[:8]):
            selected.append(dict(panel="AB"[n % 2], domain=domain, path=r["path"], gitBlob=r["sha"], size=r["size"]))
    assert len(selected) == 24 and len({Path(r["path"]).stem for r in selected}) == 24
    return selected


def retrieve(r):
    p = CACHE / r["path"]
    if p.exists():
        data = p.read_bytes()
    else:
        assert r["path"].startswith("data/") and ".." not in Path(r["path"]).parts
        url = f"https://raw.githubusercontent.com/Yale-LILY/QMSum/{REV}/{r['path']}"
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
    obj = b"blob " + str(len(data)).encode() + b"\x00" + data
    assert hashlib.sha1(obj).hexdigest() == r["gitBlob"] and len(data) == r["size"]
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_bytes(data)
    return {**r, "sha256": hashlib.sha256(data).hexdigest()}


def main():
    selected = select_meetings()
    study.write_once(OUT / "transcript-identities.json", dict(revision=REV, files=selected))
    with ThreadPoolExecutor(4) as pool:
        verified = list(pool.map(retrieve, selected))
    study.write_once(OUT / "transcript-provenance.json", dict(revision=REV, files=verified))
    print("Verified", len(verified), "published transcript blobs", flush=True)


if __name__ == "__main__":
    main()
