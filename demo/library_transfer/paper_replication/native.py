"""Independent two-model answer sessions and original protocol's double-blind adjudication."""

import argparse
import gzip
import hashlib
import json
from types import SimpleNamespace

from demo.library_transfer.eval import study
from demo.library_transfer.paper_overviews.freeze import sha
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet

from .selection import HERE, OUT

ARMS = ["authorSection", "matchedSection", "fixed500", "fixed5000", "leafOnly"]


def stage(panel):
    return "paper-section-" + panel.lower()


def freeze(panel):
    here = OUT / "inputs" / panel
    name = stage(panel)
    out = study.root_for(name)
    out.mkdir(exist_ok=True)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    complete = OUT / "packets" / (panel + "-complete.json")
    man = json.loads(complete.read_text())
    assert man["source"] == sha(OUT / "retrieval-lock.json")
    rows = []
    for q in study.read(here / "selection.json"):
        p = OUT / "packets" / panel / (q["id"] + ".json.gz")
        assert sha(p) == man["files"][p.name]
        r = json.loads(gzip.decompress(p.read_bytes()))
        f = here / "corpus" / r["doc"]
        assert sha(f) == r["sourceSHA256"]
        src = Source(f.read_text().removesuffix("\n"))
        lines = src.text.splitlines()
        arms = {}
        renderer = Packet(src, r["doc"], 900)
        for a in ARMS:
            v = r["views"][a + "/900"]
            text = "\n\n".join(renderer.card(x, y) for x, y in v["ranges"])
            assert hashlib.sha256(text.encode()).hexdigest() == v["sha256"]
            sources = []
            for x, y in v["ranges"]:
                for n in range(src.line(x), src.line(y - 1) + 1):
                    pos = src.lines[n - 1]
                    lo, hi = max(0, x - pos), min(len(lines[n - 1]), y - pos)
                    if lo < hi:
                        s = lines[n - 1][lo:hi]
                        assert s in text
                        sources.append(
                            dict(
                                document=r["doc"],
                                source_sha256=r["sourceSHA256"],
                                start_line=n,
                                end_line=n,
                                start_char=lo,
                                end_char=hi,
                                text=s,
                            )
                        )
            arms[a] = dict(text=text, tokens=v["tokens"], sources=sources)
        rows.append(dict(id=q["id"], question=q["question"], arms=arms))
    raw = out / "reader-packets.json"
    study.write_once(raw, rows)
    args = SimpleNamespace(
        stage=name,
        arms=ARMS,
        cap=900,
        reuse_baselines=None,
        packets_file=raw,
        seal_file=[
            x.resolve()
            for x in [
                HERE / "native.py",
                HERE / "protocol.md",
                OUT / "retrieval-lock.json",
                OUT / "combined-sources-lock.json",
                complete,
                raw,
            ]
        ],
    )
    study.freeze(args, out, here.resolve())


def run(panel, workers=2):
    if not 1 <= workers <= 4:
        raise ValueError("One to four participating answer workers")
    name = stage(panel)
    out = study.root_for(name)
    freeze(panel)
    with study.context(out, name):
        assert study.native.live.USAGE_CEILING == 90
        if not (out / "answers.json").exists():
            study.answers(out, name, True, workers)
        study.answers(out, name, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)
        # The original meter persisted one included-account observation before each native attempt.
        import subprocess
        import sys

        subprocess.run([sys.executable, str(study.HERE / "meters.py"), "--stage", name], cwd=study.ROOT, check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("freeze", "finish"))
    p.add_argument("panel", choices=("A", "B"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    freeze(a.panel) if a.action == "freeze" else run(a.panel, a.workers)
