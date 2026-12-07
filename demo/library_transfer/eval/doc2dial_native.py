"""Freeze the confirmed government whole-library opening, compare four readers and replay actual Codex answers."""

import argparse
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import sleep
from types import SimpleNamespace

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens

sys.path.insert(0, str(study.HERE))
from paired_resource_costs import estimate  # noqa: E402

from demo.library_transfer.eval import meters  # noqa: E402

OUT = study.root_for("native-doc2dial-sections")
D = trial.OUT
SHORT = ("fixed125", "near125", "fixed190", "near190")
TREATMENT = "wholeSection"


def prepare():
    if (OUT / "freeze.json").exists():
        study.verify_seal(OUT)
        return
    confirmation = study.read(D / "confirmation.json")
    selected = study.read(D / "nomination.json")["selected"]
    assert confirmation["independentlyConfirmed"]
    scope, cap = selected["scope"], selected["cap"]
    assert scope == "library" and cap == 300
    primary = ["fixed500", "artificial", TREATMENT]
    short = [z for z in study.read(D / "A/short-controls.json")["summary"] if z["cap"] == cap and z["scope"] == scope]
    challenger = min(short, key=lambda z: (-z["solution"], SHORT.index(z["arm"])))["arm"]
    arms = primary + [challenger]
    panels = {}
    gold = []
    opened = defaultdict(dict)
    seals = [
        Path(__file__),
        D / "short-control-protocol.json",
        D / "source-protocol.json",
        D / "confirmation.json",
        D / "nomination.json",
        D / "literal-reference-audit.json",
        D / "selection-lock.json",
    ]
    for name in ("A", "B"):
        d = D / name
        records = study.read(d / "gold.json")
        gold.extend(records)
        for q in records:
            assert q["id"] not in panels
            panels[q["id"]] = name
        docs = {k: reader.Source(k, (d / "corpus" / k).read_text()) for k in study.read(d / "files.json")}
        seals.extend(d / "corpus" / f for f in docs)
        seals.extend(
            d / f for f in ("gold.json", "files.json", "proof.json", "openings.json.gz", "short-controls.json")
        )
        a = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
        b = study.read(d / "short-controls.json")["rows"]
        for z in [*a, *b]:
            if (z["scope"], z["cap"]) != (scope, cap) or z["arm"] not in arms:
                continue
            cards = [docs[k].card(reader.Span(k, i, j)) for k, i, j in z["ranges"]]
            text = "\n\n".join(cards)
            assert tokens(text) == z["tokens"] <= cap
            if z["arm"] in primary:
                assert study.qc.digest(text.encode()) == z["textSHA256"]
            assert z["arm"] not in opened[z["id"]]
            opened[z["id"]][z["arm"]] = dict(text=text, tokens=z["tokens"], ranges=z["ranges"])
    fixture = OUT / "fixture"
    fixture.mkdir(parents=True, exist_ok=True)
    study.write_once(fixture / "gold.json", gold)
    args = SimpleNamespace(arms=arms, stage=OUT.name, cap=cap, reuse_baselines=None, seal_file=seals)
    qs, _ = study.design(args, OUT, fixture)
    assert len(opened) == 32 and all(set(v) == set(arms) for v in opened.values())
    study.write_once(OUT / "panels.json", panels)
    study.write_once(OUT / "packets.json", [dict(**q, **opened[q["id"]]) for q in qs])
    study.write_once(
        OUT / "freeze.json",
        dict(
            designSHA256=study.filehash(OUT / "design.json"),
            panelsSHA256=study.filehash(OUT / "panels.json"),
            packetsSHA256=study.filehash(OUT / "packets.json"),
            confirmation=study.filehash(D / "confirmation.json"),
            strongestShortOnAOnly=challenger,
            note="Two independent answer models, identical question and 300-token evidence budget, one independent "
            "fresh context per query/model/arm. Both independent blind reviews and adjudications use the same "
            "publisher responses. Sensitivity subset is the pre-native question/evidence validity audit.",
        ),
    )
    study.verify_seal(OUT)
    print("Frozen 256 native queries", arms, study.filehash(OUT / "freeze.json"), flush=True)


def run(workers):
    study.verify_seal(OUT)
    with study.context(OUT, OUT.name):
        if not (OUT / "answers.json").exists():
            study.answers(OUT, OUT.name, True, workers)
        study.answers(OUT, OUT.name, False, workers)
        if not (OUT / "reviews.json").exists():
            study.grades(OUT, True, workers)
        study.grades(OUT, False, workers)
        meters.capture(OUT.name)


def report():
    d, qs = study.verify_seal(OUT)
    panels = study.read(OUT / "panels.json")
    assert study.filehash(OUT / "panels.json") == study.read(OUT / "freeze.json")["panelsSHA256"]
    audited = {r["id"]: r["classification"] for r in study.read(D / "literal-reference-audit.json")["rows"]}
    answers = {(r["id"], r["tier"], r["arm"]): r for r in study.read(OUT / "answers.json")}
    rr = study.read(OUT / "reviews.json")
    assert rr["answersSHA256"] == study.filehash(OUT / "answers.json")
    merged = defaultdict(dict)
    for g in rr["rows"]:
        i, t, a = g["id"], g["tier"], g["arm"]
        merged[t, i][a] = {
            **answers[i, t, a],
            **g,
            "genre": qs[i]["genre"],
            "followupCalls": 0,
            "sourceTokens": qs[i][a]["tokens"],
        }
    origins = {q["id"]: q["sourceDocument"] for q in study.read(OUT / "fixture/gold.json")}
    assert len(set(origins.values())) == len(origins) == 32
    genres = {i: q["genre"] for i, q in qs.items()}
    sets = {"all": merged, "source-valid": {k: v for k, v in merged.items() if audited[k[1]] == "usable"}}
    for name in ("A", "B"):
        sets[name] = {k: v for k, v in merged.items() if panels[k[1]] == name}
    for t in study.native.MODELS:
        sets[t] = {k: v for k, v in merged.items() if k[0] == t}
    for genre in set(genres.values()):
        sets[genre] = {k: v for k, v in merged.items() if genres[k[1]] == genre}
    rs = {}
    for label, cohort in sets.items():
        stats = {}
        contrasts = {}
        for arm in d["arms"]:
            selected = [z[arm] for z in cohort.values()]
            stats[arm] = dict(
                n=len(selected),
                supported=sum(z["supported"] for z in selected),
                correct=sum(z["correct"] for z in selected),
                meanSourceTokens=mean(z["sourceTokens"] for z in selected),
                fullProviderTokens=mean(z["usage"]["input_tokens"] + z["usage"]["output_tokens"] for z in selected),
                medianSeconds=median(z["elapsedMs"] / 1000 for z in selected),
            )
            if arm != TREATMENT:
                contrasts[arm] = dict(
                    accuracy=paired(cohort, arm, TREATMENT, origins),
                    resources=estimate(cohort, origins, genres, TREATMENT, arm),
                )
        rs[label] = dict(arms=stats, contrasts=contrasts)
    study.write_once(
        OUT / "results.json",
        dict(
            inputs={k: study.filehash(OUT / (k + ".json")) for k in ("freeze", "answers", "reviews", "quota-guard")},
            method="Paired by source article and model, with family stratification.",
            cohorts=rs,
        ),
    )
    print(rs["all"]["arms"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "run", "report"))
    cli.add_argument("--workers", type=int, default=2, choices=(1, 2, 3, 4))
    cli.add_argument("--wait-production", action="store_true")
    a = cli.parse_args()
    if a.action == "prepare":
        prepare()
    elif a.action == "run":
        if a.wait_production:
            for panel in ("u1", "u2"):
                stage = study.root_for("production-window-5500-" + panel)
                while not (stage / "quota-guard.json").is_file():
                    sleep(15)
        run(a.workers)
        report()
    else:
        report()
