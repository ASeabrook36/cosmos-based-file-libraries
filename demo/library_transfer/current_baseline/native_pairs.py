"""Join independently verified native outcomes for the parameter confirmation without peeking at partial panels."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEOMETRY
from demo.library_transfer.geometry.join import intervals, verify_stage
from demo.library_transfer.geometry.report import table

from .sizes import OUT, REGISTRY


def analyze():
    geometry = {(r["panel"], r["id"]): r for r in study.read(GEOMETRY / "rows.json")}
    overlap = {(r["panel"], r["id"]): r for r in study.read(OUT / "opening-overlap.json")["rows"]}
    records = []
    missing = {}
    for label in ("u1", "u2", "scope-b", "scope-c"):
        panel, base_stage = REGISTRY[label]
        stage = "current-size-" + label
        status, data = verify_stage(stage)
        if not data:
            missing[stage] = status["status"]
            continue
        controls = {"current500Near": data}
        _, base = verify_stage(base_stage)
        for arm in ("flat", "nearby", "raw425_neighbor"):
            other = data if arm in data["arms"] else base
            if arm == "raw425_neighbor" and (not other or arm not in other["arms"]):
                _, other = verify_stage("raw-" + base_stage)
            if other and arm in other["arms"]:
                assert other["qs"] == data["qs"] and other["cap"] == data["cap"]
                controls[arm] = other
            else:
                missing[f"{stage}/{arm}"] = "matching fully graded earlier comparator unavailable"
        exposure = study.read(OUT / label / "exposure.json")["arms"]
        half = {
            k: {r["id"]: r["formatSensitiveCorrected"] for r in exposure[v]}
            for k, v in [("current500Near", "v500Nearby"), ("current425Near", "v425Nearby")]
        }
        for (tier, qid, arm), ans in data["answers"].items():
            if arm != "current425Near":
                continue
            loc = geometry[panel, qid]
            for baseline, ref in controls.items():
                original = ref["answers"][tier, qid, baseline]
                supported = data["grades"][tier, qid, arm]["supported"]
                before = ref["grades"][tier, qid, baseline]["supported"]

                def total(a):
                    return a["usage"]["input_tokens"] + a["usage"]["output_tokens"]

                key = [half[k][qid] for k in ("current500Near", "current425Near")]
                opening = (
                    "unavailable"
                    if None in key
                    else (
                        "gained full known proof"
                        if key == [False, True]
                        else "lost full known proof"
                        if key == [True, False]
                        else "both have full known proof"
                        if key == [True, True]
                        else "neither has full known proof"
                    )
                )
                records.append(
                    dict(
                        panel=panel,
                        stage=stage,
                        tier=tier,
                        baseline=baseline,
                        id=qid,
                        cluster=loc["cluster"],
                        validity=loc["validity"],
                        geometry=loc["geometry"],
                        opening=opening,
                        openingCharacterJaccard=overlap[panel, qid]["jaccard"],
                        identicalProductionPrompt=overlap[panel, qid]["samePromptText"],
                        supported=supported,
                        before=before,
                        delta=int(supported) - int(before),
                        tokenChange=total(ans) - total(original),
                        elapsedChangeMs=ans["elapsedMs"] - original["elapsedMs"],
                    )
                )

    def aggregate(group):
        return dict(
            n=len(group),
            clusters=len({r["cluster"] for r in group}),
            after=sum(r["supported"] for r in group),
            before=sum(r["before"] for r in group),
            gains=sum(r["delta"] == 1 for r in group),
            losses=sum(r["delta"] == -1 for r in group),
            differencePP=round(100 * mean(r["delta"] for r in group), 2),
            clusterInterval=intervals(group),
            meanTokenChange=round(mean(r["tokenChange"] for r in group), 1),
            medianElapsedChangeSeconds=round(median(r["elapsedChangeMs"] for r in group) / 1000, 2),
        )

    panel_names = ["U1", "U2", "Published-B", "Published-C"]
    combined = {"standalone U1+U2": {"U1", "U2"}, "named B+C": {"Published-B", "Published-C"}}
    rows = []
    mechanisms = []
    invariance = []
    for tag, panels in [*((p, {p}) for p in panel_names), *combined.items()]:
        for base in ("current500Near", "flat", "nearby", "raw425_neighbor"):
            for tier in ("luna", "sol"):
                group = [r for r in records if r["panel"] in panels and r["tier"] == tier and r["baseline"] == base]
                if {r["panel"] for r in group} != panels:
                    continue
                for subset, eligible in [
                    ("all", group),
                    ("valid source targets", [r for r in group if r["validity"] in (None, "valid")]),
                ]:
                    if subset != "all" and len(eligible) == len(group):
                        continue
                    rows.append(dict(panel=tag, tier=tier, comparator=base, inclusion=subset, **aggregate(eligible)))
                if base == "current500Near":
                    for exact in (True, False):
                        matching = [r for r in group if r["identicalProductionPrompt"] == exact]
                        if matching:
                            invariance.append(dict(panel=tag, tier=tier, samePrompt=exact, **aggregate(matching)))
                    by_open = defaultdict(list)
                    for r in group:
                        by_open[r["opening"]].append(r)
                    mechanisms += [dict(panel=tag, tier=tier, opening=k, **aggregate(g)) for k, g in by_open.items()]
    return dict(rows=rows, sourceRelation=mechanisms, promptInvariance=invariance, pending=missing, allCases=records)


def run():
    import json

    data = analyze()
    (OUT / "native-pairs.json").write_text(json.dumps(data, indent=2) + "\n")
    md = [
        "# Supported answers, elapsed time and total tokens in paired tests",
        "A single question in a single model is a pair. Combined panels appear after both have fully verified rows. "
        "The difference compares 425/50 with adjacency against the listed control, using identical user wording. "
        "Intervals resample original document clusters with 4,000 draws. Time and tokens refer to the answer call, "
        "including cached input and output. Times reflect shared service load.",
        table(
            [
                "Panel",
                "Model",
                "Control",
                "Inclusion",
                "425 vs control / N",
                "Gains",
                "Losses",
                "Delta pp [95%]",
                "Mean total token delta",
                "Median paired elapsed delta (s)",
            ],
            [
                [
                    r["panel"],
                    r["tier"],
                    r["comparator"],
                    r["inclusion"],
                    f"{r['after']} vs {r['before']} / {r['n']}",
                    r["gains"],
                    r["losses"],
                    f"{r['differencePP']} {r['clusterInterval']}",
                    r["meanTokenChange"],
                    r["medianElapsedChangeSeconds"],
                ]
                for r in data["rows"]
            ],
        ),
    ]
    if data["pending"]:
        md.extend(["## Pending", table(["Stage or comparison", "Reason"], list(data["pending"].items()))])
    (OUT / "native-pairs.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    run()
