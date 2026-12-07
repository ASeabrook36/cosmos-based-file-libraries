"""Materialize verified public safetensors and tokenizer assets for offline page retrieval."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from urllib.request import urlopen

MODEL = "ModernVBERT/colmodernvbert-merged"
REVISION = "a8b921f15ec3c8ba4264d40e1dbd7d77ea1336f0"
ROOT = Path("/private/tmp/library-public-bench/visual-page-index")
EXTENSIONS = {".json", ".safetensors", ".jinja"}


def valid(path, item):
    if not path.is_file() or path.stat().st_size != item["size"]:
        return False
    with path.open("rb") as f:
        if item.get("lfs"):
            return hashlib.file_digest(f, "sha256").hexdigest() == item["lfs"]["sha256"]
        h = hashlib.sha1(f"blob {item['size']}\0".encode())
        while data := f.read(1024 * 1024):
            h.update(data)
        return h.hexdigest() == item["blobId"]


def load(manifest):
    m = json.loads(manifest.read_bytes())
    assert m["id"] == MODEL and m["sha"] == REVISION
    base = ROOT / "model"
    for item in m["siblings"]:
        name = item["rfilename"]
        path = base / name
        if path.suffix not in EXTENSIONS:
            continue
        assert base.resolve() in path.resolve().parents
        if valid(path, item):
            continue
        path.parent.mkdir(exist_ok=True, parents=True)
        temp = path.with_name(path.name + ".partial")
        for i in range(3):
            try:
                url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
                with urlopen(url, timeout=120) as response, temp.open("wb") as stream:
                    shutil.copyfileobj(response, stream, 1024 * 1024)
                if not valid(temp, item):
                    raise ValueError(f"Unverified source bytes for {name}")
                temp.replace(path)
                break
            except (OSError, ValueError):
                if i == 2:
                    raise
                time.sleep(2**i)
        print(name, item["size"], flush=True)
    return base


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    print(load(p.parse_args().manifest))
