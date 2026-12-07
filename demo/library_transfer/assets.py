"""Install or verify the public, pinned model files for the local demo."""

import argparse
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

MINI = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/"
FILES = {
    "model.onnx": (MINI + "onnx/model.onnx", "759c3cd2b7fe7e93933ad23c4c9181b7396442a2ed746ec7c1d46192c469c46e"),
    "tokenizer.json": (MINI + "tokenizer.json", "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"),
}


def digest(path):
    with path.open("rb") as h:
        return hashlib.file_digest(h, "sha256").hexdigest()


def ensure(directory, verify):
    if not verify:
        directory.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in FILES.items():
        target = directory / name
        if target.exists() or verify:
            if not target.is_file() or digest(target) != expected:
                raise ValueError(f"Missing or mismatched pinned asset: {target}")
        else:
            fd, raw = tempfile.mkstemp(dir=directory, prefix=".download-")
            tmp = Path(raw)
            try:
                with os.fdopen(fd, "wb") as dest, urllib.request.urlopen(url, timeout=120) as source:
                    while chunk := source.read(1024 * 1024):
                        dest.write(chunk)
                if digest(tmp) != expected:
                    raise ValueError(f"Download did not match the pinned digest for {name}")
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
        print(expected, name)


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--directory", type=Path, required=True)
    c.add_argument("--verify", action="store_true")
    a = c.parse_args()
    ensure(a.directory, a.verify)


if __name__ == "__main__":
    main()
