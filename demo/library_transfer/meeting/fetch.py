"""Download and verify the public QMSum test transcripts, with original file and revision identities."""
import argparse
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REV = "83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e"
DOMAINS = ("Product", "Academic", "Committee")


def fetch(tree, target):
    inventory = json.loads(tree.read_bytes())
    assert inventory["sha"] == REV and not inventory["truncated"]
    files = [r for r in inventory["tree"] if any(r["path"].startswith(f"data/{d}/test/") for d in DOMAINS)
             and r["path"].endswith(".json")]
    assert len(files) == 35
    def one(item):
        key = item["path"]
        path = target / key
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            data = path.read_bytes()
        else:
            url = f"https://raw.githubusercontent.com/Yale-LILY/QMSum/{REV}/{key}"
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read()
        obj = b"blob " + str(len(data)).encode() + b"\0" + data
        assert hashlib.sha1(obj).hexdigest() == item["sha"] and len(data) == item["size"]
        path.write_bytes(data)
        return {"path":key, "bytes":len(data), "sha256":hashlib.sha256(data).hexdigest()}
    with ThreadPoolExecutor(4) as pool:
        records = list(pool.map(one, files))
    (target/"manifest.json").write_text(json.dumps({"revision":REV,"files":records},indent=2)+"\n")
    print(len(records), "verified original transcripts", sum(r["bytes"] for r in records), "bytes")


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--tree", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    fetch(a.tree, a.out)
