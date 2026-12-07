"""Fetch only the pinned public research inputs. Existing verified files are reused."""

import argparse
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from demo.library_transfer.bird_table_transfer import run as bird

from . import prepare

ASSETS = {
    "spider": [
        (
            prepare.ARCHIVE,
            prepare.SHA,
            "https://huggingface.co/datasets/HAL-9001/spider-databases/resolve/"
            "4a01bbac6520cd35b216db9e1724e5e1ada60aa4/spider_data.zip",
        ),
    ],
    "bird": [
        (
            bird.ARCH,
            bird.ARCH_SHA,
            "https://huggingface.co/datasets/HAL-9001/bird-dev/resolve/"
            "837584317bf7e3d86a3f6d257bd5553b7e03e171/dev.zip",
        ),
        (
            bird.QUESTIONS,
            bird.Q_SHA,
            "https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106/resolve/"
            "3c11fb193e5439b338e23677fa0aae11e8b85db9/data/dev_20251106-00000-of-00001.json",
        ),
    ],
}


def fetch(path: Path, expected: str, url: str):
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists():
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Source checksum mismatch at {path}")
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        artifact = Path(temporary.name)
        try:
            digest = hashlib.sha256()
            with urlopen(url, timeout=120) as response:
                for chunk in iter(lambda: response.read(2**20), b""):
                    digest.update(chunk)
                    temporary.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"Published source checksum mismatch for {path.name}")
            temporary.flush()
            artifact.replace(path)
        finally:
            artifact.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", choices=tuple(ASSETS) + ("all",))
    selection = cli.parse_args().source
    for source, assets in ASSETS.items():
        if selection in (source, "all"):
            for path, expected, url in assets:
                fetch(path, expected, url)
                print("Verified", path)
