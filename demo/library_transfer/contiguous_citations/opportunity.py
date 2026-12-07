"""Measure headroom on every source packet before the native answers are graded."""

import gzip
import json
from collections import defaultdict
from statistics import mean

from demo.library_transfer.claim_evidence import heading_only
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import native
from .reader import joined


def run():
    stats = defaultdict(list)

    def add(family, cap, arm, pages, view):
        blocks = view["blocks"]
        new, before, after = joined(pages, blocks)
        reference = view.get("tokens", view.get("sourceTokens"))
        assert tokens(before) == reference <= cap
        stats[family, cap, arm].append((before != after, len(blocks) - len(new), reference - tokens(after)))

    for p in "AB":
        base = native.sources.LOCAL / p
        lookup = {f.stem: study.read(f) for f in (base / "sources").glob("*.json")}
        raw = native.unpack(native.sources.OUT / p / "library.json.gz")["rows"]
        for r in raw:
            pages = [lookup[x] for x in r["docs"]]
            for a in native.ARMS[:2]:
                add("conversation", r["cap"], a, pages, r["packets"][a])
        base = native.WIKI / p
        pages = heading_only.corpus(base).pages
        manifest = study.read(base / "repair-search/complete.json")["questions"]
        for uid, fingerprint in manifest.items():
            f = base / "repair-search" / (uid + ".json.gz")
            assert study.filehash(f) == fingerprint
            for cap, row in json.loads(gzip.decompress(f.read_bytes()))["cases"].items():
                for a in native.ARMS[:2]:
                    add("article", int(cap), a, pages, row["views"][a])
    output = {
        "/".join(map(str, k)): dict(
            n=len(v),
            changed=sum(c for c, _, _ in v),
            meanFewerBlocks=mean(n for _, n, _ in v),
            meanSavedTokens=mean(n for _, _, n in v),
            maxSavedTokens=max(n for _, _, n in v),
        )
        for k, v in sorted(stats.items())
    }
    study.write_once(
        native.OUT / "opportunity.json", dict(groups=output, design=study.filehash(native.OUT / "freeze.json"))
    )
    for k, v in output.items():
        if "/900/" in k:
            print(k, v)


if __name__ == "__main__":
    run()
