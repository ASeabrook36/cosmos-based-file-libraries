"""Separate truly changed menus from identically prompted independent native replicas."""

from collections import Counter, defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row

from . import prepare, results


def run():
    stage = study.root_for("capability-menu-granularity")
    plan = study.read(stage / "paired-eligibility.json")
    assert plan["packetsSHA256"] == study.filehash(stage / "packets.json")
    _, packets = study.verify_seal(stage)
    rows = results.collect(stage)
    pairs = defaultdict(dict)
    for r in rows:
        pairs[r["tier"], r["id"]][r["arm"]] = r
    checks, cohorts = {}, {}
    for group in ("different", "identical"):
        ids = plan[group]
        subset = {k: v for k, v in pairs.items() if k[1] in ids}
        for q in ids:
            r = packets[q]
            a = prepare.prompt(r, "filewide")
            b = prepare.prompt(r, "regionwide")
            assert (a == b) == (group == "identical")
            checks[q] = [study.qc.digest(z.encode()) for z in (a, b)]
        paired = analysis.paired(subset, "filewide", "regionwide", {q: packets[q]["document"] for q in ids})
        metrics = {}
        for tier in study.native.MODELS:
            for arm in ("filewide", "regionwide"):
                samples = [p[arm] for (t, _), p in subset.items() if t == tier]
                metrics[tier + "/" + arm] = {
                    "n": len(samples),
                    "fullySupported": sum(v["supported"] for v in samples),
                    "failedAttempts": sum(len(v["errors"]) for v in samples),
                    "sourceTokens": round(mean(v["evidenceTokens"] for v in samples), 1),
                    "menuTokens": round(mean(v["menuTokens"] for v in samples), 1),
                    "opened": dict(Counter(x["kind"] for v in samples for x in v["successful"])),
                }
        cohorts[group] = {"n": len(ids), "paired": paired, "metrics": metrics}
    result = {
        "reviewSHA256": study.filehash(stage / "reviews.json"),
        "preregisteredInputs": study.filehash(stage / "paired-eligibility.json"),
        "promptHashes": checks,
        "cohorts": cohorts,
    }
    study.write_once(stage / "actual-granularity-contrast.json", result)
    body = [
        "# When did file-level and region-level menus actually differ?",
        "",
        "The filewide menu lists every recognized action for that file on each hit. The regionwide menu "
        "lists only the actions supported at the specific hit. Every option in either menu has the same "
        "480-token ceiling. Both models see the same initial evidence and can request exactly the same sources. "
        "All 24 questions remain in the primary comparison. Before any model saw this specific comparison, "
        "the input strings identified seven questions with different menus and 17 with identical menus.",
        "",
        table_row(
            [
                "Menu inputs",
                "Model",
                "Filewide / regionwide supported",
                "Filewide / regionwide errors",
                "Filewide / regionwide original tokens",
                "Filewide / regionwide menu tokens",
            ]
        ),
        table_row(["---", "---", "---:", "---:", "---:", "---:"]),
    ]
    for grp, series in cohorts.items():
        for tier in study.native.MODELS:
            a, b = [series["metrics"][tier + "/" + arm] for arm in ("filewide", "regionwide")]
            metrics = [f"{a[k]} / {b[k]}" for k in ("fullySupported", "failedAttempts", "sourceTokens", "menuTokens")]
            body.append(table_row([f"{grp.title()} · {series['n']} questions", tier.title(), *metrics]))
    body.append("")
    for group, data in cohorts.items():
        s = data["paired"]
        lo, hi = s["pairedClusterBootstrap95PP"]
        body.extend(
            [
                f"In the {group}-input group, the regionwide runs had {s['wins']} paired wins, "
                f"{s['losses']} losses and {s['ties']} ties. The difference was {s['gainPP']:+.2f} "
                f"points, with a file-clustered 95% interval of {lo:+.2f} to {hi:+.2f} points.",
                "",
            ]
        )
    body.extend(
        [
            "The price-only contrast is reported with the complete menu trial. On the 17 identical pairs of "
            "presentations, stochastic model responses and model-judgment variability can both cause different "
            "final supported-answer outcomes.",
            "",
            "[Exact prompt and choice comparisons](capability-menu-granularity/actual-granularity-contrast.json) · "
            "[Recorded primary menus](capability-menu-3-arms.md)",
            "",
        ]
    )
    path = study.RECORDS / "capability-menu-granularity.md"
    value = "\n".join(body)
    if path.exists():
        assert path.read_text() == value
    else:
        path.write_text(value)
    print(path, flush=True)


if __name__ == "__main__":
    run()
