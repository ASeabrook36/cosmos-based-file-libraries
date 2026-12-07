"""Verify one new raw multiscale answering arm on each standalone whole-library panel."""

import argparse
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis

from . import append_study, index_footprint, raw_warm, study
from .compact_finish import wait_for

ARMS = ["flat", "structure", "raw425_neighbor", "raw_multiscale"]


def seal(panel):
    stage = "raw-" + panel
    parent = study.root_for(panel + "-base")
    out = study.root_for(stage)
    design, base = study.verify_seal(parent)
    fixture = study.ROOT / design["fixture"]
    supplied = study.RECORDS / (panel + "-control-packets.json")
    rawfile = study.RECORDS / (panel + "-raw.json")
    raw = {r["id"]: r for r in study.read(rawfile)}
    controls = study.read(supplied)
    assert set(raw) == set(base) == {r["id"] for r in controls}
    for r in controls:
        q = r["id"]
        for name in design["arms"]:
            assert all(r["arms"][name][k] == base[q][name][k] for k in ("text", "tokens", "sources"))
        v = raw[q]["arms"]["raw_multiscale"]
        assert v["resolvedDocument"] is None and v["searchQuery"] == r["question"] == base[q]["question"]
        assert all(r["arms"]["raw_multiscale"][k] == v[k] for k in ("text", "tokens", "sources"))
    path = out / "reader-packets.json"
    study.write_once(path, controls)
    files = [
        study.HERE / "raw_unscoped_extensions.py",
        study.HERE / "append_study.py",
        rawfile,
        supplied,
        parent / "freeze.json",
    ]
    files.extend(f for f in (study.TRIAL / "raw_controls").iterdir() if f.is_file())
    args = argparse.Namespace(
        stage=stage, cap=900, arms=ARMS, seal_file=files, reuse_baselines=panel + "-base", packets_file=path
    )
    study.freeze(args, out, fixture)


def costs(panel):
    out = study.root_for("raw-" + panel)
    if not (out / "raw-warm.json").exists():
        raw_warm.bench(panel, study.read(study.RECORDS / (panel + "-raw.json")))
    if not (out / "footprint.json").exists():
        study.write_once(out / "footprint.json", index_footprint.run(panel + "-base", False))


def results(panel):
    out = study.root_for("raw-" + panel)
    parent = study.root_for(panel + "-base")
    design, views = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    corpus = fixture / "corpus"
    gold = {r["id"]: r for r in study.read(fixture / "gold.json")}
    lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
    data = defaultdict(dict)
    per_arm = {}
    for stage in (parent, out):
        _, ps = study.verify_seal(stage)
        answers = {(r["tier"], r["id"], r["arm"]): r for r in study.read(stage / "answers.json")}
        for review in study.read(stage / "reviews.json")["rows"]:
            t, q, a = review["tier"], review["id"], review["arm"]
            r = answers[t, q, a]
            if a in data[t, q]:
                assert r["thread"] == data[t, q][a]["thread"] and review["caseId"] == data[t, q][a]["caseId"]
                continue
            data[t, q][a] = {**r, **review, "genre": gold[q]["genre"], "tokens": ps[q][a]["tokens"]}
            per_arm.setdefault(a, {})[q] = analysis.packet_result(gold[q], ps[q][a], lines)["wholeWitnessesExposed"]
    names = sorted(per_arm)
    totals = {}
    for t in study.native.MODELS:
        for a in names:
            rows = [m[a] for (tier, _), m in data.items() if tier == t]
            totals[t + "/" + a] = {
                "questions": len(rows),
                "correct": sum(r["correct"] for r in rows),
                "supported": sum(r["supported"] for r in rows),
                "meanSourceTokens": round(mean(r["tokens"] for r in rows), 1),
                "meanProviderTokens": round(
                    mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows), 1
                ),
            }
    result = {
        "panel": panel,
        "questions": len(views),
        "documents": len(lines),
        "results": totals,
        "allEvidence": {
            a: {"keyed": sum(z is not None for z in g.values()), "complete": sum(bool(z) for z in g.values())}
            for a, g in per_arm.items()
        },
        "versusMultiscale": {
            a: analysis.paired(data, "raw_multiscale", a, {k: k for k in gold}) for a in names if a != "raw_multiscale"
        },
        "newPhysicalAnswers": len({r["thread"] for r in study.read(out / "answers.json") if not r["reusedFrom"]}),
        "reviewSourceSHA256": study.filehash(out / "reviews.json"),
    }
    study.write_once(out / "raw-comparison.json", result)
    print(panel, totals, flush=True)


def serve(panel, workers):
    parent = study.root_for(panel + "-base")
    out = study.root_for("raw-" + panel)
    wait_for(parent / "answers.json")
    with study.context(out, "raw-" + panel):
        append_study.answers("raw-" + panel, True, workers)
        append_study.answers("raw-" + panel, False, workers)
        wait_for(parent / "reviews.json")
        study.grades(out, True, workers)
        study.grades(out, False, workers)
    results(panel)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("seal", "costs", "finish"))
    p.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    args = p.parse_args()
    if args.action == "finish":
        for previous in ("raw-external-b-scoped", "raw-unscoped"):
            wait_for(study.root_for(previous) / "raw-comparison.json")
    for panel in ("u1", "u2"):
        if args.action == "seal":
            seal(panel)
        elif args.action == "costs":
            costs(panel)
        else:
            serve(panel, args.workers)
