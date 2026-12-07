"""Reuse the frozen QASPER reader verbatim on each of the two original, disjoint release splits."""

import argparse
import gzip
import json
from unittest.mock import patch

from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.paper_tree import trial as frozen
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.dense import DenseEncoder

from . import controls
from .selection import HERE, OUT


def seal():
    code = [HERE / k for k in ("protocol.md", "source_run.py", "controls.py", "native.py", "report.py")]
    source = OUT / "combined-sources-lock.json"
    locked = json.loads(source.read_text())
    for entry in locked["panels"]:
        inputs = OUT / "inputs" / entry["panel"]
        for f, h in entry["files"].items():
            assert sha(inputs / f) == h
    assert sha(frozen.OUT / "lock.json") == "7b8bdfafb585c3e911a9d1f7ec3b9eb5527171e86e90aa898f16e9b11b8ff7d8"
    original = json.loads((frozen.OUT / "lock.json").read_text())
    for f, h in original["code"].items():
        assert sha(frozen.HERE / f) == h
    save(
        OUT / "retrieval-lock.json",
        dict(
            source=sha(source),
            inheritedReader=sha(frozen.OUT / "lock.json"),
            current={f.name: sha(f) for f in code},
            nativeArms=["authorSection", "matchedSection", "fixed500", "fixed5000", "leafOnly"],
            budgets=[900, 5500],
        ),
    )


def run(panel):
    seal()
    inputs = OUT / "inputs" / panel
    rows = json.loads((inputs / "selection.json").read_text())
    dest = OUT / "packets" / panel
    dest.mkdir(parents=True, exist_ok=True)
    with DenseEncoder(CACHE) as encoder, patch.object(frozen, "PAPERS", inputs):
        for i, q in enumerate(rows):
            target = dest / (q["id"] + ".json.gz")
            if target.exists():
                continue
            raw = frozen.one(q, encoder, i)
            src = Source((inputs / "corpus" / raw["doc"]).read_text().removesuffix("\n"))
            extra, metadata = controls.views(src, raw["doc"], q["question"], encoder)
            raw["views"].update(extra)
            raw["extraIndex"] = metadata
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), mtime=0))
            tmp.rename(target)
            print(panel, i + 1, "/", len(rows), q["id"], flush=True)
    save(
        OUT / "packets" / (panel + "-complete.json"),
        dict(source=sha(OUT / "retrieval-lock.json"), files={p.name: sha(p) for p in sorted(dest.glob("*.json.gz"))}),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("panel", choices=("A", "B"))
    run(p.parse_args().panel)
