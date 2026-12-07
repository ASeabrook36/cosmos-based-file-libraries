"""Open a recorded real paper result and its original citations, with optional complete native answers."""

import argparse
import gzip
import hashlib
import json

from demo.library_transfer.eval import study
from demo.library_transfer.paper_overviews.freeze import sha
from demo.library_transfer.paper_tree.nodes import Source, sections
from demo.library_transfer.paper_tree.pack import Packet

from .native import stage
from .selection import OUT


def display(panel, prefix, arms, cap, full, native):
    root = OUT / "inputs" / panel
    qs = [q for q in study.read(root / "selection.json") if q["id"].startswith(prefix)]
    if len(qs) != 1:
        raise SystemExit(f"The question prefix matches {len(qs)} questions in panel {panel}.")
    q = qs[0]
    uid = q["id"]
    packet = OUT / "packets" / panel / (uid + ".json.gz")
    raw = json.loads(gzip.decompress(packet.read_bytes()))
    f = root / "corpus" / raw["doc"]
    assert sha(f) == raw["sourceSHA256"]
    src = Source(f.read_text().removesuffix("\n"))
    units, _ = sections(src)
    renderer = Packet(src, raw["doc"], cap)
    results = {r["id"]: r for r in study.read(OUT / "results" / panel / "source-scores.json")}[uid]["results"]
    answers = {}
    grades = {}
    if native:
        run = study.root_for(stage(panel))
        if cap != 900 or not (run / "quota-guard.json").exists():
            raise SystemExit("Native answers require the complete verified 900-token study for this panel.")
        answers = {(r["tier"], r["arm"]): r for r in study.read(run / "answers.json") if r["id"] == uid}
        grades = {(r["tier"], r["arm"]): r for r in study.read(run / "reviews.json")["rows"] if r["id"] == uid}
    print(f"# {q['question'].strip()}\n\n{q['title']}\n\n[Original paper](https://arxiv.org/abs/{q['paper']})")
    for arm in arms:
        key = f"{arm}/{cap}"
        if key not in raw["views"]:
            raise SystemExit(f"Unknown reader or unavailable allowance: {key}")
        v = raw["views"][key]
        text = "\n\n".join(renderer.card(a, b) for a, b in v["ranges"])
        assert hashlib.sha256(text.encode()).hexdigest() == v["sha256"]
        state = "Complete" if results[key]["highlights"] else "Incomplete"
        print(f"\n## {arm}\n\n{state} publisher-highlight evidence, {v['tokens']} rendered tokens.")
        for i, e in enumerate(v["trace"], 1):
            lo, hi = e["node"]
            middle = (lo + hi) // 2
            name = next(n.path[-1] for n in units if n.lo <= middle < n.hi)
            shown = ", ".join(f"L{src.line(a)}–L{src.line(b - 1)}" for a, b in e["added"])
            print(
                f"\n{i}. {e['kind'].capitalize()} from the candidate across L{src.line(lo)}–L{src.line(hi - 1)} "
                f"(midpoint in *{name}*). The model received {shown}, adding {e['visibleTokenDelta']} rendered tokens."
            )
        if full:
            print("\n" + text)
        for (tier, a), ans in answers.items():
            if a != arm:
                continue
            graded = "Fully supported" if grades[tier, arm]["supported"] else "Incomplete or unsupported"
            print(f"\n### {tier}\n\n{graded}.\n\n{ans['answer']}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("A", "B"))
    p.add_argument("question_prefix")
    p.add_argument("--arms", nargs="+", default=["authorSection", "fixed500"])
    p.add_argument("--budget", type=int, default=900, choices=(900, 5500))
    p.add_argument("--full", action="store_true")
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    display(a.panel, a.question_prefix, a.arms, a.budget, a.full, a.native)
