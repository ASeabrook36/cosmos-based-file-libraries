"""Build the private WCA corpus and quoted gold from pinned publisher files and public coordinates."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from urllib.request import urlopen

BASE = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        p = Path(f.name)
    p.replace(path)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def evidence_gold(keys, sources):
    rows = []
    for k in keys:
        claims = []
        for claim in k["claims"]:
            evidence = []
            for ref in claim["evidence"]:
                lo, hi, name = ref["start"], ref["end"], ref["file"]
                if name not in sources or not 1 <= lo <= hi <= len(sources[name]) or hi - lo > 9:
                    raise ValueError(f"Invalid evidence at {k['id']}: {ref}")
                evidence.append({**ref, "quote": "\n".join(sources[name][lo - 1 : hi])})
            claims.append({**claim, "evidence": evidence})
        rows.append({**k, "claims": claims})
    return rows


def materialize(dest, *, existing=None, standalone=False):
    inputs = json.loads((BASE / "sources.json").read_bytes())
    sources = {}
    for entry in inputs:
        name = entry["name"]
        path = dest / "corpus" / name
        if path.exists():
            raw = path.read_bytes()
        elif existing:
            raw = (existing / name).read_bytes()
        else:
            url = entry["url"]
            expected = f"https://raw.githubusercontent.com/thewca/wca-regulations/{entry['commit']}/"
            if not url.startswith(expected):
                raise ValueError("Expected immutable publisher origin")
            with urlopen(url, timeout=45) as response:
                raw = response.read()
        if sha(raw) != entry["sha256"] or len(raw) != entry["bytes"]:
            raise ValueError(f"Release bytes differ for {name}")
        if not path.exists():
            save(path, raw)
        lines = raw.decode("utf-8").splitlines()
        if len(lines) != entry["lines"] or entry["edition"] not in lines[2]:
            raise ValueError(f"Release structure differs for {name}")
        sources[name] = lines
    if standalone:
        return
    key = json.loads((BASE / "gold-references.json").read_bytes())
    manifest = json.loads((BASE / "manifest.json").read_bytes())
    out = dest / "evaluation"
    for name, val, checksum in [
        ("gold.json", evidence_gold(key, sources), manifest["goldSHA256"]),
        ("questions.json", [{k: r[k] for k in ("id", "question")} for r in key], manifest["questionsSHA256"]),
    ]:
        raw = json_bytes(val)
        if sha(raw) != checksum:
            raise ValueError(f"{name} failed frozen digest")
        save(out / name, raw)
    save(out / "manifest.json", (BASE / "manifest.json").read_bytes())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--from-local", type=Path, help="Directory of existing SHA-verified opaque source files")
    p.add_argument("--sources-only", action="store_true", help="Fetch the inputs before running source-only authors")
    a = p.parse_args()
    materialize(a.dataset, existing=a.from_local, standalone=a.sources_only)
