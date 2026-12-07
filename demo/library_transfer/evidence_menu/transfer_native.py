"""Confirm ranked ranges with independent native answers, blinded graders and exact-size controls."""

import argparse
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import append_study, study
from demo.library_transfer.eval.compact_finish import wait_for

from . import transfer

NATIVE = [transfer.NOTE, *transfer.PRIMARY, "flat_at_ranked_tokens"]


def stage(panel):
    return "menu-transfer-native-" + panel


def intent():
    target = study.RECORDS / "menu-transfer-native-intent.json"
    files = [study.TRIAL / "evidence_menu/transfer_native.py", study.HERE / "append_study.py", study.HERE / "study.py"]
    record = {
        "panels": list(transfer.PANELS),
        "arms": NATIVE,
        "models": study.native.MODELS,
        "includedIfEligible": True,
        "codeSHA256": {str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
    }
    study.write_once(target, record)
    return target


def prepare(panel):
    sealed_intent = intent()
    promotion = study.RECORDS / "menu-transfer-promotion.json"
    if not study.read(promotion)["eligibleForNativeConfirmation"]:
        raise ValueError("The prespecified source screen did not advance this candidate")
    source = study.root_for("menu-transfer-" + panel)
    parent = study.root_for(panel + "-base")
    design, _ = study.verify_seal(parent)
    fixture = study.ROOT / design["fixture"]
    out = study.root_for(stage(panel))
    raw = source / "reader-packets.json"
    sealed = source / "source-freeze.json"
    assert study.read(sealed)["packetSHA256"] == study.filehash(raw)
    files = [
        sealed,
        sealed_intent,
        promotion,
        study.RECORDS / "menu-transfer-preregistration.json",
        study.RECORDS / "menu-transfer-evaluator-correction.json",
        study.TRIAL / "evidence_menu/transfer_native.py",
        study.HERE / "append_study.py",
    ]
    args = argparse.Namespace(
        stage=stage(panel), cap=900, arms=NATIVE, seal_file=files, reuse_baselines=panel + "-base", packets_file=raw
    )
    study.freeze(args, out, fixture)


def results(panel):
    main = study.root_for(stage(panel))
    data = defaultdict(dict)
    sources = [
        (main, NATIVE),
        (study.root_for(panel + "-base"), ["flat", "nearby", "structure", "raw425_neighbor"]),
        (study.root_for("raw-" + panel), ["raw_multiscale"]),
    ]
    for folder, names in sources:
        _, views = study.verify_seal(folder)
        ans = {(r["tier"], r["id"], r["arm"]): r for r in study.read(folder / "answers.json")}
        for v in study.read(folder / "reviews.json")["rows"]:
            t, q, a = v["tier"], v["id"], v["arm"]
            if a not in names:
                continue
            r = ans[t, q, a]
            data[t, q][a] = {**v, **r, "genre": views[q]["genre"], "tokens": views[q][a]["tokens"]}
    names = sorted(next(iter(data.values())))
    groups = {q: q for _, q in data}
    metrics = {}
    for t in study.native.MODELS:
        for a in names:
            all_rows = [m[a] for (ti, _), m in data.items() if ti == t]
            metrics[t + "/" + a] = {
                "questions": len(all_rows),
                "supported": sum(r["supported"] for r in all_rows),
                "correct": sum(r["correct"] for r in all_rows),
                "meanOriginalTokens": round(mean(r["tokens"] for r in all_rows), 1),
                "meanInput": round(mean(r["usage"]["input_tokens"] for r in all_rows), 1),
                "meanCachedInput": round(mean(r["usage"]["cached_input_tokens"] for r in all_rows), 1),
                "meanOutput": round(mean(r["usage"]["output_tokens"] for r in all_rows), 1),
                "medianNativeSeconds": round(median(r["elapsedMs"] / 1000 for r in all_rows), 2),
            }
    compared = {a: analysis.paired(data, a, transfer.NOTE, groups) for a in names if a != transfer.NOTE}
    study.write_once(
        main / "supported-comparison.json",
        {
            "panel": panel,
            "metrics": metrics,
            "versusCandidate": compared,
            "reviewSHA256": {folder.name: study.filehash(folder / "reviews.json") for folder, _ in sources},
        },
    )
    print(panel, metrics, flush=True)


def finish(panel, workers):
    prepare(panel)
    name = stage(panel)
    out = study.root_for(name)
    parent = study.root_for(panel + "-base")
    wait_for(parent / "answers.json")
    with study.context(out, name):
        append_study.answers(name, True, workers)
        append_study.answers(name, False, workers)
        wait_for(parent / "reviews.json")
        study.grades(out, True, workers)
        study.grades(out, False, workers)
    wait_for(study.root_for("raw-" + panel) / "raw-comparison.json")
    results(panel)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("intent", "seal", "finish", "report"))
    p.add_argument("panel", nargs="?", choices=transfer.PANELS)
    p.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    a = p.parse_args()
    if a.action == "intent":
        print(intent())
    elif a.panel is None:
        p.error("panel required")
    elif a.action == "finish":
        finish(a.panel, a.workers)
    elif a.action == "seal":
        prepare(a.panel)
    else:
        results(a.panel)
