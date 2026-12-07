"""Publish a complete one-stage comparison, and later its matched native join when both stages have finished."""

import argparse
from pathlib import Path

from demo.library_transfer.eval import study

from . import report, verify
from .run import OUT


def persist(target, body):
    if target.exists():
        assert target.read_text() == body
    else:
        target.write_text(body)


def publish(paired):
    report.run(paired)
    if not paired:
        verify.verify()
    src = study.read(OUT / "results.json")
    g = src["groups"]
    n = study.read(OUT / "upstream-size-census.json")
    guard = study.read(OUT / "quota-guard.json")
    v = study.read(OUT / "offline-verification.json")
    if paired:
        both = study.read(OUT / "paired-to-native.json")["groups"]
        lines = [
            "# Ordinary whole-table answers compared with the native table operation",
            "All 32 original questions have completed answers and independent source grades in both studies. "
            "The ordinary model received the original table in source order under a 5,000-token cap. "
            "The earlier native stages used 160 or 900 tokens. All 32 whole tables fit and the median was 515 tokens.",
            "| Model / allowance | Ordinary complete table | Ranked passages | Operation on "
            "visible cells | Operation on all cells |",
            "|---|---:|---:|---:|---:|",
        ]
        for tier, label in [("luna", "Luna"), ("sol", "Sol")]:
            for cap in (160, 900):
                vals = [
                    both[f"{tier}/{arm}/{cap}"]["primaryNative"]["supported"] for arm in ("ordinary", "visible", "full")
                ]
                lines.append(
                    f"| {label}, {cap} | {g[tier]['supported']}/32 | {vals[0]}/32 | {vals[1]}/32 | {vals[2]}/32 |"
                )
        lines += [
            "",
            "The cells above count complete, independently supported answers. The middle two native conditions and "
            "the all-row operation use the separate trial’s original frozen arms. The latter two include an actual "
            "model planning turn before the source-only final answer. The complete-table reader uses one final turn.",
            "",
            "| Method across both tiers | Exact values / 64 | Supported / 64 | Mean source "
            "tokens | Mean provider input | Mean output | Median seconds |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for label, d in [
            ("Complete table, 5,000 cap", g["all"]),
            *[
                (f"{arm}, {cap} cap", both[f"all/{arm}/{cap}"]["primaryNative"])
                for cap in (160, 900)
                for arm in ("ordinary", "visible", "full")
            ],
        ]:
            lines.append(
                f"| {label} | {d['exact']} | {d['supported']} | {d['source']:.0f} | "
                f"{d['providerInput']:.0f} | {d['output']:.0f} | {d['medianSeconds']:.2f} |"
            )
        for cap in (160, 900):
            diff = both[f"all/full/{cap}"]["wholeMinusPrimary"]["supported"]
            lo, hi = diff["interval"]
            lines += [
                "",
                f"Against whole-table operation at {cap} tokens, complete ordinary reading gained {diff['wins']} and "
                f"lost {diff['losses']} model/question pairs. The paired difference was {diff['gainPercent']:+.1f} "
                f"percentage points, with a 95% source-clustered bootstrap interval from "
                f"{lo:+.1f} to {hi:+.1f} points.",
            ]
        lines += [
            "",
            "[Paired results, all controls and resource costs](native-table-ordinary-5k/paired-to-native.json) · "
            "[Full-table-only grades and limitations](ordinary-full-tables.md)",
        ]
        dest = OUT.parent / "ordinary-vs-calculated-tables.md"
    else:
        lines = [
            "# What happens when the ordinary agent can read the entire original table",
            f"On 32 original human questions, Sol returned the published values for {g['sol']['exact']}/32 and a fully "
            f"supported answer for {g['sol']['supported']}/32. Luna reached {g['luna']['exact']}/32 and "
            f"{g['luna']['supported']}/32, respectively. Each answer used one actual source-only model turn with "
            "the same instructions, schema and support rubric as the smaller-budget native calculation study.",
            "| Models | Correct published values | Fully supported | Mean visible source "
            "tokens | Mean provider input (cached subset) | Mean provider output | Median seconds |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for k in ("luna", "sol", "all"):
            d = g[k]
            lines.append(
                f"| {k.title()} | {d['exact']}/{d['n']} | {d['supported']}/{d['n']} | "
                f"{d['source']:.1f} | {d['providerInput']:.0f} ({d['cachedInput']:.0f}) | "
                f"{d['output']:.0f} | {d['medianSeconds']:.2f} |"
            )
        lines += [
            "",
            "**How large were the tables?** They contained 17 data rows at the median and 60 at the maximum. "
            "The full original table, one original line-range citation and the same small preview took 204–2,575 "
            "rendered tokens, with a median of 515. Twenty-five of the 32 fit even in 900 tokens. The original "
            "900-token ranked-neighbor control exposed every nonempty data cell on 23/32. Giving tables in "
            "their physical source order when they fit is also a presentation change.",
            "",
            f"Across the entire public unseen split, {n['fits']['5000']['questions']:,}/{n['questions']:,} questions "
            f"referenced a full table that fit under 5,000 tokens. "
            f"{n['fits']['900']['questions']:,} also fit under 900. "
            "A many-thousand-row worksheet is a different task from most of this benchmark.",
            "",
            f"Two independent blinded reviews examined all {v['independentSourceCards']} candidate answers that "
            "matched the published values. A third reviewer decided disagreements. The rubric requires a genuine "
            "source citation and enough evidence for every requested row relationship or calculation. Each grade "
            "was replayed against its original session and source coordinates.",
            "",
            f"Provider input includes the measured cached subset. Accepted attempts and any excluded source-only "
            f"turns are included. Offline grading is excluded from per-answer latency and tokens. The audited "
            f"ledger recorded {guard['acceptedAttempts']} accepted attempts and {guard['excludedAttempts']} excluded "
            "attempts. All recorded account meter readings were under the 90% safety cutoff. No Azure was used.",
            "",
            "[Per-question answer and cost records](native-table-ordinary-5k/results.json) · "
            "[Complete support votes](native-table-ordinary-5k/grades.json) · [Source-size "
            "census](native-table-ordinary-5k/upstream-size-census.json) · "
            "[Frozen procedure](../../demo/library_transfer/table_5k/protocol.md)",
        ]
        dest = OUT.parent / "ordinary-full-tables.md"
    # Markdown tables require an empty line between adjacent prose and the table header.
    final = []
    for line in lines:
        if final and (
            line.startswith("|") and not final[-1].startswith("|") or (len(final) == 1 and final[0].startswith("# "))
        ):
            final.append("")
        final.append(line)
    persist(Path(dest), "\n".join(final) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--paired", action="store_true")
    publish(cli.parse_args().paired)
