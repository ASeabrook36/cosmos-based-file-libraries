"""Build the official, hash-pinned comparison compiler into a new local executable."""

import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build(archive, output):
    meta = json.loads((HERE / "sources.json").read_bytes())["releaseArchives"]["tzcode2026f.tar.gz"]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != meta["sha256"]:
        raise ValueError("Compiler archive hash differs")
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".tzcode-") as folder:
        root = Path(folder)
        with tarfile.open(archive) as tf:
            for member in tf.getmembers():
                if not member.isreg() or Path(member.name).name != member.name:
                    raise ValueError("Unexpected archive member")
                (root / member.name).write_bytes(tf.extractfile(member).read())
        # The tarball already contains the publisher's version file. Do not regenerate it from unrelated data archives.
        subprocess.run(["make", "-o", "version", "zic"], cwd=root, check=True, env={"PATH": os.defpath, "LC_ALL": "C"})
        version = subprocess.run([root / "zic", "--version"], check=True, capture_output=True, text=True).stdout.strip()
        if version != "zic (tzcode) 2026f":
            raise ValueError("Unexpected compiler version: " + version)
        os.link(root / "zic", output)
        print(version, hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    build(a.archive, a.output)
