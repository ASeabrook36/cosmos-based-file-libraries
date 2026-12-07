"""Join locked source choices to the exact recorded interactive trajectories."""

from collections import defaultdict
from hashlib import sha256
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import family_transfer, source_shape


def run():
    choices_file = source_shape.OUT / "choices.json"
    choices = study.read(choices_file)
    assert all(study.filehash(source_shape.HERE / f) == h for f, h in choices["implementation"].items())
    groups = defaultdict(dict)
    clusters, seals, permutation = {}, {}, defaultdict(list)
    for panel, plan in choices["panels"].items():
        name = "interactive-" + panel.lower()
        out = study.root_for(name)
        design, packets = study.verify_seal(out)
        rows, sources, seals[panel] = family_transfer.load_stage(name, panel)
        assert study.filehash(out / "packets.json") == plan["packets"]
        initial = study.root_for(design["openingStage"]) / "reader-packets.json"
        opening = {q["id"]: q["arms"] for q in study.read(initial)}
        for a in study.read(out / "answers.json"):
            uid, tier, arm = a["id"], a["tier"], a["arm"]
            prompt = (
                f"{design['instructions']}\n\nQuestion\n{packets[uid]['question']}"
                f"\n\nOpening source excerpts\n{packets[uid][arm]['text']}"
            )
            witness = study.read(out / "sessions" / a["receipt"] / "receipt.json")
            assert witness["promptSHA256"] == a["promptSHA256"] == study.qc.digest(prompt.encode())
            assert witness["arm"] == arm and witness["model"] == design["models"][tier]
        # Preserve exactly the number of files assigned to the structural reader in each panel.
        n_structured = sum(v["primary"] == "structure" for v in plan["files"].values())
        assignments = [
            set(
                sorted(plan["files"], key=lambda n, s=seed, p=panel: sha256(f"{s}/{p}/{n}".encode()).digest())[
                    :n_structured
                ]
            )
            for seed in range(100)
        ]
        for (tier, uid), result in rows.items():
            choice = plan["decisions"][uid]
            key = panel + "-" + uid
            clusters[key] = panel + "|" + sources[uid]
            alternatives = {
                "flat": "flat",
                "nearby": "nearby",
                "structure": "structure",
                "sourceShape": choice["arm"],
                "neighborFallback": "structure" if choice["arm"] == "structure" else "nearby",
            }
            data = {}
            for label, arm in alternatives.items():
                val = result[arm]
                search_ms = opening[uid][arm]["retrievalMs"]
                if label in {"sourceShape", "neighborFallback"} and arm != "flat":
                    search_ms += opening[uid]["flat"]["retrievalMs"]
                data[label] = dict(**val, openingMs=search_ms, totalSeconds=val["elapsedSeconds"] + search_ms / 1000)
            for label in ("all", panel, tier, result["flat"]["genre"]):
                groups[label][tier, key] = data
            for seed, selected in enumerate(assignments):
                arm = "structure" if choice["firstFile"] in selected else "flat"
                permutation[seed].append(result[arm]["supported"])
    results = {}
    for label, rows in groups.items():
        totals = {}
        for arm in next(iter(rows.values())):
            values = [v[arm] for v in rows.values()]
            totals[arm] = dict(
                **family_transfer.totals(values),
                meanChargedOpeningMs=mean(v["openingMs"] for v in values),
                medianEndToEndSeconds=median(v["totalSeconds"] for v in values),
            )
        results[label] = dict(
            totals=totals, paired={a: paired(rows, a, "sourceShape", clusters) for a in ("flat", "nearby", "structure")}
        )
    random_totals = [sum(v) for v in permutation.values()]
    build_times = {p: sum(study.read(source_shape.OUT / f"{p}-profile-timing.json").values()) for p in "BC"}
    report = dict(
        groups=results,
        choices=study.filehash(choices_file),
        stages=seals,
        countMatchedAssignments=random_totals,
        extraLocalIngestMs=build_times,
        scope="Every file was represented by its imported source text. Original trials gave agents file "
        "scope when the question specified the title. Both model responses remain paired per question. "
        "This replay charges both a preliminary flat query and the selected structured or nearby query.",
    )
    study.write_once(source_shape.OUT / "results.json", report)
    print({a: v["supported"] for a, v in results["all"]["totals"].items()}, flush=True)


if __name__ == "__main__":
    run()
