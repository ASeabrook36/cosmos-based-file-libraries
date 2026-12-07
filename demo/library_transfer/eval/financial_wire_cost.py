"""Compare native response resources with paired sensitivity to the intervening included-window change."""

from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.eval import financial_wire_native as trial
from demo.library_transfer.eval import study


def calculate():
    design, qs = study.verify_seal(trial.OUT)
    source = {p["id"]: p["document"] for p in study.read(study.ROOT / design["fixture"] / "sample.json")["rows"]}
    genres = {k: q["genre"] for k, q in qs.items()}
    where = {}
    for phase in ("included-supplement", "fresh-window"):
        for f in (trial.OUT / phase / "meter").glob("*.json"):
            folder = study.read(f)["folder"]
            if folder and folder.startswith("sessions/answer/"):
                assert where.setdefault(folder.removeprefix("sessions/"), phase) == phase
    aa = study.read(trial.OUT / "answers.json")
    matches = defaultdict(dict)
    arm_phases = defaultdict(Counter)
    for a in aa:
        q = qs[a["id"]][a["arm"]]
        phase = where[a["receipt"]]
        arm_phases[a["arm"]][phase] += 1
        matches[a["tier"], a["id"]][a["arm"]] = {
            **a,
            "followupCalls": 0,
            "phase": phase,
            "sourceTokens": q["sourceTokens"],
            "toolTokens": q["tokens"],
        }
    rs = {}
    for label, chosen in [
        ("overall", matches),
        *[
            (phase, {k: v for k, v in matches.items() if all(z["phase"] == phase for z in v.values())})
            for phase in ["included-supplement", "fresh-window"]
        ],
        ("crossWindow", {k: v for k, v in matches.items() if len({z["phase"] for z in v.values()}) > 1}),
    ]:
        if not chosen:
            continue
        arms = {}
        for arm in trial.ARMS:
            vs = [v[arm] for v in chosen.values()]
            arms[arm] = dict(
                n=len(vs),
                source=mean(r["sourceTokens"] for r in vs),
                visibleTool=mean(r["toolTokens"] for r in vs),
                meanFullTokens=mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in vs),
                medianSeconds=median(r["elapsedMs"] for r in vs) / 1000,
                meanSeconds=mean(r["elapsedMs"] for r in vs) / 1000,
            )
        rs[label] = dict(arms=arms, paired=trial.estimate(chosen, source, genres, trial.ROWS, trial.BASE))
    study.write_once(
        trial.OUT / "window-cost-sensitivity.json",
        dict(
            answersSHA256=study.filehash(trial.OUT / "answers.json"),
            phaseCounts={k: dict(v) for k, v in arm_phases.items()},
            cohorts=rs,
            scope="All 96 actual sessions. Original source lookup and host display were completed before "
            "model dispatch. Model service latency includes provider scheduling and normal host load.",
        ),
    )
    print(rs["overall"]["arms"], {k: rs[k]["paired"]["n"] for k in rs})


if __name__ == "__main__":
    calculate()
