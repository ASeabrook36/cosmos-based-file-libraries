"""Rebuild a workspace index in an empty directory and check every content hash before restoring missing cache files."""

import argparse
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import index


def restore(panel, check_only):
    sealed = study.read(index.OUT / panel / "index-lock.json")
    original = index.CACHE
    live = original / "local-index-v1" / panel
    with tempfile.TemporaryDirectory(dir=original) as td:
        scratch = Path(td)
        cache = scratch / "working"
        cache.mkdir()
        (cache / "input").symlink_to(original / "input", target_is_directory=True)
        record = scratch / "record"
        stage = record / panel
        stage.mkdir(parents=True)
        (stage / "intake").symlink_to(index.OUT / panel / "intake", target_is_directory=True)
        with patch.object(index, "OUT", record), patch.object(index, "CACHE", cache):
            index.build(panel)
        rebuilt = study.read(stage / "index-lock.json")
        for key in sealed.keys() - {"buildSeconds"}:
            if sealed[key] != rebuilt[key]:
                raise ValueError(f"Independent reconstruction differs in {key}")
        if not check_only:
            source = cache / "local-index-v1" / panel
            live.mkdir(parents=True, exist_ok=True)
            for name in (*sealed["files"], "design.json"):
                target = live / name
                if target.exists():
                    if study.filehash(target) != study.filehash(source / name):
                        raise ValueError(f"Existing cache differs: {target}")
                else:
                    os.link(source / name, target)
        print(panel, len(sealed["files"]), "artifacts reproduced from original inputs")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=index.PANELS)
    cli.add_argument("--check-only", action="store_true")
    args = cli.parse_args()
    restore(args.panel, args.check_only)
