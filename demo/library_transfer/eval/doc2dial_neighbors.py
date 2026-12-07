"""Compare authored sections, shuffled boundaries and ordinary nearby passages across complete libraries."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import doc2dial_native as original
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens

ARMS = ["fixed500", "fixed125", "near125", "near190", "artificial", "wholeSection"]
SOURCES = {"original": original.D, "new": study.root_for("doc2dial-agency-replication")}
STAGES = {k: study.root_for("native-doc2dial-neighbors-" + k) for k in SOURCES}


def prepare(which):
    out = STAGES[which]
    data = SOURCES[which]
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    out.mkdir(parents=True, exist_ok=True)
    plan = dict(
        arms=ARMS,
        cap=300,
        scope="library",
        models=study.native.MODELS,
        analysis="Always measure all six readers at 300, including the raw 125 and 190-token neighbor controls. "
        "Pool and also report agencies, panels, each model and the independently marked reference-valid subset. "
        "The new library is tested regardless of source score. Original receipt reuse requires a matching physical "
        "prompt, model, question and arm; new subjects always get new sessions.",
        maximumWorkers=3,
    )
    study.write_once(out / "plan.json", plan)
    study.write_once(
        out / "source-protocol.json", dict(study=which, selection=study.filehash(data / "selection-lock.json"))
    )
    public = []
    panels = {}
    opened = defaultdict(dict)
    keep = [
        Path(__file__),
        out / "plan.json",
        data / "literal-reference-audit.json",
        data / "selection-lock.json",
        data / "source-protocol.json",
    ]
    for p in ("A", "B"):
        d = data / p
        gold = study.read(d / "gold.json")
        public.extend(gold)
        for z in gold:
            assert z["id"] not in panels
            panels[z["id"]] = p
        metadata = study.read(d / "files.json")
        surfaces = {k: reader.Source(k, (d / "corpus" / k).read_text()) for k in metadata}
        keep.extend(d / "corpus" / k for k in metadata)
        keep.extend(d / k for k in ("gold.json", "files.json", "proof.json", "short-controls.json", "openings.json.gz"))
        primary = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
        secondary = study.read(d / "short-controls.json")["rows"]
        for z in primary + secondary:
            arm = z["arm"]
            if z["scope"] != "library" or z["cap"] != 300 or arm not in ARMS:
                continue
            qid = z["id"]
            txt = "\n\n".join(surfaces[k].card(reader.Span(k, i, j)) for k, i, j in z["ranges"])
            assert tokens(txt) == z["tokens"] <= 300
            if "textSHA256" in z:
                assert z["textSHA256"] == study.qc.digest(txt.encode())
            assert arm not in opened[qid]
            opened[qid][arm] = dict(text=txt, tokens=z["tokens"], ranges=z["ranges"])
    fix = out / "fixture"
    fix.mkdir(exist_ok=True)
    study.write_once(fix / "gold.json", public)
    parent = original.OUT.name if which == "original" else None
    args = SimpleNamespace(arms=ARMS, stage=out.name, cap=300, seal_file=keep, reuse_baselines=parent)
    qs, _ = study.design(args, out, fix)
    assert all(set(z) == set(ARMS) for z in opened.values()) and len(panels) == len(qs)
    study.write_once(out / "panels.json", panels)
    study.write_once(out / "packets.json", [dict(**q, **opened[q["id"]]) for q in qs])
    study.write_once(
        out / "freeze.json",
        dict(
            designSHA256=study.filehash(out / "design.json"),
            panelsSHA256=study.filehash(out / "panels.json"),
            packetsSHA256=study.filehash(out / "packets.json"),
            planSHA256=study.filehash(out / "plan.json"),
        ),
    )
    study.verify_seal(out)
    print(
        which,
        "seal",
        study.filehash(out / "freeze.json"),
        "physical answer sessions needed",
        len(qs) * 2 * (2 if parent else 6),
        flush=True,
    )


def run(which, workers):
    with patch.multiple(original, OUT=STAGES[which], D=SOURCES[which]):
        original.run(workers)
        original.report()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "run"))
    cli.add_argument("which", choices=SOURCES)
    cli.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    a = cli.parse_args()
    if a.action == "prepare":
        prepare(a.which)
    else:
        run(a.which, a.workers)
