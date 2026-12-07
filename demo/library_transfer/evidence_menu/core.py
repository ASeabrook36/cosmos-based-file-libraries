"""Complete the candidate versus token-matched multiscale comparison on a whole independent library first."""

import argparse
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study

from . import transfer, transfer_native

CORE = [transfer.NOTE, "multiscale_at_ranked_tokens"]


def prepare(panel):
    promotion = study.RECORDS / "menu-transfer-promotion.json"
    assert study.read(promotion)["eligibleForNativeConfirmation"]
    source = study.root_for("menu-transfer-" + panel)
    path = source / "reader-packets.json"
    assert study.read(source / "source-freeze.json")["packetSHA256"] == study.filehash(path)
    parent = study.root_for(panel + "-base")
    design, prior = study.verify_seal(parent)
    rows = study.read(path)
    for r in rows:
        controls = [v["text"] for v in prior[r["id"]].values() if isinstance(v, dict) and "text" in v]
        new = [r["arms"][a]["text"] for a in CORE]
        # Share receipts before dispatch if a later panel contains identical inputs.
        assert len(set(new)) == len(CORE) and not set(controls) & set(new)
    stage = "menu-core-" + panel
    out = study.root_for(stage)
    files = [transfer_native.intent(), promotion, source / "source-freeze.json", study.TRIAL / "evidence_menu/core.py"]
    args = argparse.Namespace(stage=stage, cap=900, arms=CORE, seal_file=files, reuse_baselines=None, packets_file=path)
    study.freeze(args, out, study.ROOT / design["fixture"])
    return stage, out


def report(panel):
    out = study.root_for("menu-core-" + panel)
    d, rs = study.verify_seal(out)
    names = CORE.copy()
    stages = [(out, names.copy())]
    for stage, extra in (
        (panel + "-base", ["flat", "nearby", "structure", "raw425_neighbor"]),
        ("raw-" + panel, ["raw_multiscale"]),
    ):
        loc = study.root_for(stage)
        if (loc / "reviews.json").exists():
            stages.append((loc, extra))
            names.extend(extra)
    data = defaultdict(dict)
    for loc, allowed in stages:
        _, views = study.verify_seal(loc)
        answers = {(r["tier"], r["id"], r["arm"]): r for r in study.read(loc / "answers.json")}
        for r in study.read(loc / "reviews.json")["rows"]:
            t, q, a = r["tier"], r["id"], r["arm"]
            if a in allowed:
                data[t, q][a] = {
                    **r,
                    **answers[t, q, a],
                    "sourceTokens": views[q][a]["tokens"],
                    "genre": views[q]["genre"],
                }
    metrics = {}
    for t in study.native.MODELS:
        for a in names:
            group = [r[a] for (ti, _), r in data.items() if ti == t]
            metrics[t + "/" + a] = {
                "n": len(group),
                "correct": sum(r["correct"] for r in group),
                "fullySupported": sum(r["supported"] for r in group),
                "meanSourceTokens": round(mean(r["sourceTokens"] for r in group), 1),
                "meanInput": round(mean(r["usage"]["input_tokens"] for r in group), 1),
                "meanCachedInput": round(mean(r["usage"]["cached_input_tokens"] for r in group), 1),
                "meanOutput": round(mean(r["usage"]["output_tokens"] for r in group), 1),
                "medianNativeSeconds": round(median(r["elapsedMs"] for r in group) / 1000, 2),
            }
    result = {
        "panel": panel,
        "seededStudy": d["seed"],
        "entirePanel": len(rs),
        "metrics": metrics,
        "paired": {a: analysis.paired(data, a, transfer.NOTE, {q: q for q in rs}) for a in names if a != transfer.NOTE},
        "includedReviewFiles": {loc.name: study.filehash(loc / "reviews.json") for loc, _ in stages},
    }
    name = "supported-" + str(len(names)) + "-arms.json"
    study.write_once(out / name, result)
    print(panel, metrics, flush=True)


def finish(panel, workers):
    stage, out = prepare(panel)
    with study.context(out, stage):
        study.answers(out, stage, True, workers)
        study.answers(out, stage, False, workers)
        study.grades(out, True, workers)
        study.grades(out, False, workers)
    report(panel)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=transfer.PANELS)
    p.add_argument("action", choices=("prepare", "finish", "report"))
    p.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    a = p.parse_args()
    if a.action == "finish":
        finish(a.panel, a.workers)
    elif a.action == "prepare":
        prepare(a.panel)
    else:
        report(a.panel)
