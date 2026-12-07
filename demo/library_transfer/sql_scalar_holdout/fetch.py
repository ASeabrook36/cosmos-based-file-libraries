"""Retrieve only the four preregistered benign KaggleDBQA sources, never the unrelated archive."""

import argparse
from pathlib import Path
from urllib.request import urlopen

from demo.library_transfer.sql_table_transfer import prepare as p

CACHE = p.CACHE / "kaggle-sql-source"
D = ("StudentMathScore", "TheHistoryofBaseball", "WhatCDHipHop", "WorldSoccerDataBase")
PIN = "87fdf811af1e57d0532cb95705543c69c1272e0b"
BASE = f"https://huggingface.co/datasets/Emulated-Inc/text-to-sql-training-pool/resolve/{PIN}/raw/kaggledbqa/"


def main(databases, names):
    CACHE.mkdir(exist_ok=True)
    for db in names:
        part = f"databases/{db}/{db}.sqlite" if databases else f"examples/{db}_test.json"
        path = CACHE / Path(part).name
        if not path.exists():
            tmp = path.with_suffix(path.suffix + ".part")
            with urlopen(BASE + part, timeout=90) as src, tmp.open("wb") as dest:
                for blob in iter(lambda: src.read(1 << 20), b""):
                    dest.write(blob)
            tmp.replace(path)
        print(db, path.stat().st_size, p.study.filehash(path), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--databases", action="store_true")
    cli.add_argument("--source", choices=D, action="append")
    args = cli.parse_args()
    main(args.databases, args.source or D)
