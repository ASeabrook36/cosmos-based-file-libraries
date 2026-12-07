"""Render the completed answer, resource and validity comparison into the local government readout."""

from demo.library_transfer.eval import doc2dial_neighbor_total as report
from demo.library_transfer.eval import study

ARM = {
    "wholeSection": "Authored section",
    "artificial": "Shifted section boundaries",
    "fixed125": "125-token passage",
    "near125": "125-token passage + neighbor",
    "near190": "190-token passage + neighbor",
    "fixed500": "500-token passage",
}


def ratio(row):
    return f"{row['supported']}/{row['n']}"


def rows(cohorts, name, a):
    return cohorts[name]["arms"][a]


def paired_text(cohorts, name, a):
    r = cohorts[name]["sectionsComparedWith"][a]
    lo, hi = r["pairedClusterBootstrap95PP"]
    return f"{r['gainPP']:+.1f} [{lo:+.1f}, {hi:+.1f}]"


def main():
    result = study.read(report.DEST / "native-results.json")
    examples = study.read(report.DEST / "paired-examples.json")
    c = result["cohorts"]
    lines = [
        "# Supported answers on unseen government guidance",
        "",
        "Two models answered 64 original questions across four libraries containing 168 distinct original articles. "
        "Each model received one 300-token opening, including its source citations. The first questions came from "
        "Social Security and Veterans Affairs. The independent transfer used the same frozen readers on NY DMV and "
        "federal student-aid documents. Both models could cite only the source text they received. The two blind "
        "reviews ran as independent sessions of the stronger model. A third session resolved disagreements. "
        "[Selection and cost controls](source-comparison.md) · [Frozen independent protocol]"
        "(../doc2dial-agency-replication/protocol.md)",
        "",
        "| Reader | Initial SSA / VA | Independent DMV / student aid | Pooled fully supported | Pooled correct | "
        "Average provider tokens | Median answer seconds |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for a, title in ARM.items():
        z = rows(c, "all", a)
        lines.append(
            f"| {title} | {ratio(rows(c, 'original', a))} | {ratio(rows(c, 'new', a))} | {ratio(z)} | "
            f"{z['correct']}/{z['n']} | {z['meanFullTokens']:,.0f} | {z['p50p95Seconds'][0]:.2f} |"
        )
    lines.extend(
        [
            "",
            "## Size and direction of the effect",
            "",
            "Each entry gives the percentage-point change in fully supported answers when switching to authored "
            "sections, with a 95% interval from resampling articles within agency. Both models for a question stay "
            "together. Original comparator answers for four readers were reused by exact physical prompt and verified "
            "receipt, so shared-machine timings are less comparable on the initial cohort. All six new-agency readers "
            "were collected in balanced order. [Full paired estimates](native-results.json)",
            "",
            "| Comparator | Initial SSA / VA | Independent DMV / student aid | All questions |",
            "|---|---:|---:|---:|",
        ]
    )
    for k, title in ARM.items():
        if k != "wholeSection":
            lines.append(
                "| " + title + " | " + " | ".join(paired_text(c, x, k) for x in ("original", "new", "all")) + " |"
            )
    timing = study.read(report.DEST / "provider-attempt-cost-new.json")
    timing_cohorts = {entry["cohort"]: entry["byArm"] for entry in timing["timeByArmAndTier"]}
    complete = timing_cohorts["all"]
    attempts = sum(row["physicalAttempts"] for row in complete.values())
    completed = sum(row["sessions"] for row in complete.values())
    lines.extend(
        [
            "",
            f"On the new agencies, the provider took {attempts} physical attempts to return {completed} answers. "
            f"All six methods finished on the first attempt for {timing['casesWhereAllSixFinishedOnFirstPhysicalAttempt']}"
            f" of {timing['caseCount']} paired question/model cases. Including the time in failed provider commands, "
            + "the median / 95th-percentile answer times were "
            + ", ".join(
                f"{complete[a]['p50p95FullAttemptSeconds'][0]:.1f} / {complete[a]['p50p95FullAttemptSeconds'][1]:.1f} s "
                f"for {ARM[a].lower()}"
                for a in ("wholeSection", "near125", "near190", "fixed125")
            )
            + ". Host load and provider throttling affected those comparisons. "
            "[Answer-attempt timings and the paired first-attempt-only sensitivity](provider-attempt-cost-new.json)",
        ]
    )
    lines.extend(
        [
            "",
            "## Model, agency and source quality",
            "",
            "| Cohort | Authored section | 125-token passage | 125-token passage + neighbor "
            "| 190-token passage + neighbor |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    cohort_names = {
        "original/tier/luna": "Initial, smaller model",
        "original/tier/sol": "Initial, stronger model",
        "new/tier/luna": "Independent, smaller model",
        "new/tier/sol": "Independent, stronger model",
        "agency/ssa": "Social Security",
        "agency/va": "Veterans Affairs",
        "agency/dmv": "NY DMV",
        "agency/studentaid": "Federal student aid",
        "original/valid/first-audit": "Initial source-valid questions, first audit",
        "new/valid/first-audit": "Independent source-valid questions, first audit",
        "new/valid/independent-audit": "Independent source-valid questions, second audit",
        "scope/anchored": "Explicitly anchored wording, all agencies",
        "scope/ambiguous": "Ambiguous wording, all agencies",
        "scope/requires_scope": "Requires supplied file or context, all agencies",
        "sensitivity/new-exclude-related-articles": "Independent set excluding the two related license articles",
    }
    for key, title in cohort_names.items():
        v = [ratio(rows(c, key, k)) for k in ("wholeSection", "fixed125", "near125", "near190")]
        lines.append("| " + title + " | " + " | ".join(v) + " |")
    lines += [
        "",
        "The two related license articles share paragraphs on residence and suspensions, and their questions ask "
        "about different subjects. Alternate clustered estimates and every original question remain available. "
        "[Overlap inspection](cross-file-boilerplate.json) · "
        "[All subgroup and linked-article estimates](native-results.json)",
        "",
        "## What produced a change",
        "",
    ]
    for r in sorted(examples["examples"], key=lambda z: (z["cohort"], -z["direction"])):
        direction = "gained" if r["direction"] == 1 else "lost"
        cohort = "Initial" if r["cohort"] == "original" else "Independent"
        lines.append(f"- {cohort}, {r['agency']}. Both models {direction} support with sections on “{r['question']}”")
    lines += [
        "",
        "The example rule chooses one case in each direction per cohort where both models agree, prioritizing good "
        "original reference support and an anchored question. Each example includes both packets, four answers "
        "and the judges’ reasons. [Full paired examples and every question-level comparison](paired-examples.json)",
        "",
        "[Source-only comparisons, true reading costs and local storage](source-comparison.md) · "
        "[Original six-reader answer receipts](../native-doc2dial-neighbors-original/answers.json) · "
        "[Independent six-reader answer receipts](../native-doc2dial-neighbors-new/answers.json)",
    ]
    out = report.DEST / "handoff.md"
    content = "\n".join(lines) + "\n"
    if out.exists():
        assert out.read_text() == content
    else:
        out.write_text(content)


if __name__ == "__main__":
    main()
