"""Reconstruct one held-out search result on its original article, paper or meeting transcript."""

import argparse
import gzip
import json

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree import nodes, pack
from demo.library_transfer.reader.engine import tokens

from .fetch import OUT
from .search import ARMS, CAPS


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", nargs="?")
    p.add_argument("--list", action="store_true")
    p.add_argument("--family", choices=("squad", "qasper", "qmsum"))
    p.add_argument("--arm", choices=ARMS, default="paragraph")
    p.add_argument("--budget", type=int, choices=CAPS, default=900)
    arg = p.parse_args()
    info = study.read(OUT / "neutral.json")
    pool = [(f, q) for f in info for q in f["questions"] if not arg.family or f["family"] == arg.family]
    if arg.list:
        for f, q in pool:
            print(q["id"], f["family"], f["title"], q["question"], sep="  ")
        return
    if not arg.case:
        p.error("Supply a question ID or --list")
    index = [(f, q) for f, q in pool if q["id"].startswith(arg.case)]
    if len(index) != 1:
        p.error("Expected one matching question. Extend the ID prefix or choose a family.")
    f, q = index[0]
    doc = f["document"]
    raw = (OUT / "corpus" / doc).read_bytes()
    assert f["sha256"] == study.qc.digest(raw)
    folder = OUT / f["panel"] / f["family"]
    data = folder / (doc + ".json.gz")
    lock = study.read(folder / "sources-lock.json")
    assert lock["files"][data.name] == study.filehash(data)
    source = json.loads(gzip.decompress(data.read_bytes()))
    v = next(r for r in source["rows"] if r["id"] == q["id"])["views"][arg.arm + "/" + str(arg.budget)]
    helper = pack.Packet(nodes.Source(raw.decode()), doc, arg.budget)
    text = "\n\n".join(helper.card(a, b) for a, b in v["ranges"])
    assert study.qc.digest(text.encode()) == v["sha256"] and tokens(text) == v["tokens"]
    print(
        f["title"],
        q["question"],
        f"{arg.arm}, {v['tokens']} source tokens across {len(v['ranges'])} ranges",
        text,
        sep="\n\n",
    )


if __name__ == "__main__":
    main()
