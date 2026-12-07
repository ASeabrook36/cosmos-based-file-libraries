"""Freeze the development choice and compare identical planned searches on a disjoint news library."""

import argparse
import json
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.eval import study

HERE = Path(__file__).resolve().parent
ARMS = ["flat", "nearby", "plannedNear", "typedNear"]


def measure(fixture, rows):
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    lines = {f.name: f.read_text().splitlines() for f in (fixture / "corpus").glob("*.md")}
    by_arm = {}
    for row in rows:
        for arm, packet in row["arms"].items():
            flags = packet_result(gold[row["id"]], packet, lines)
            by_arm.setdefault(arm, []).append({**flags, "tokens": packet["tokens"]})
    return {
        arm: {
            "allPublisherEvidence": sum(x["wholeWitnessesExposed"] for x in values),
            "allPublisherDocuments": sum(x["keyedDocumentsExposed"] for x in values),
            "questions": len(values),
            "meanSourceTokens": round(mean(x["tokens"] for x in values), 1),
        }
        for arm, values in by_arm.items()
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("lock", "freeze"))
    cli.add_argument("--panel", choices=("A", "B"), default="A")
    a = cli.parse_args()
    r = study.RECORDS
    lock = r / "news-candidate-lock.json"
    files = [HERE / n for n in ("confirmation.py", "reader.py", "planned_reader.py", "planning.py", "protocol.md")]
    if a.action == "lock":
        assert a.panel == "A"
        paths = [r / "news-a-views.json", r / "news-a-planned.json", r / "news-a-planning/plans.json"]
        development = [row for p in paths[:2] for row in study.read(p)]
        study.write_once(lock, dict(
            choice="typedNear", matched="plannedNear", arms=ARMS,
            development=measure(r / "news/A", development),
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files + paths},
            decision=(
                "Highest development all-publisher-evidence among scoped alternatives. "
                "Both panels must improve complete source coverage over the matched plan to claim a field-binding effect. "
                "At least eight percentage points fully supported over both ordinary controls, a positive paired 95% "
                "lower bound versus each control on confirmation B, and positive point estimates on each model and "
                "at least two of the three task kinds are required to call this a replicated practical gain. "
                "A separate positive native difference vs plannedNear is required for an incremental scope benefit. "
                "Charge planning calls, tokens and latency to both planned arms."
            ),
        ))
        return
    spec = study.read(lock)
    assert all(study.filehash(study.ROOT / p) == h for p, h in spec["files"].items())
    prefix = "news-" + a.panel.lower()
    base, plans = [study.read(r / (prefix + "-" + suffix + ".json")) for suffix in ("views", "planned")]
    planned = {x["id"]: x for x in plans}
    assert len(base) == len(planned) == 36
    rows = []
    for x in base:
        y = planned[x["id"]]
        assert x["question"] == y["question"]
        arms = {**x["arms"], **y["arms"]}
        rows.append({**x, "arms": {name: arms[name] for name in spec["arms"]}})
    stage = prefix + "-answer"
    out = study.root_for(stage)
    out.mkdir(exist_ok=True)
    view = out / "reader-packets.json"
    study.write_once(view, rows)
    fixture = r / "news" / a.panel
    study.freeze(SimpleNamespace(stage=stage, arms=ARMS, cap=900, seal_file=files + [lock],
                                 reuse_baselines=None, packets_file=view), out, fixture)
    study.write_once(out / "source-outcomes.json", measure(fixture, rows))
    print(json.dumps(measure(fixture, rows), indent=2))


if __name__ == "__main__":
    main()
