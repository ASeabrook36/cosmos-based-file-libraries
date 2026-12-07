"""Build the comparison for the library from the completed, source-verified runs."""

import math
import statistics

from demo.library_transfer.eval import study

from . import interactive, menu_use, offline, quote_answer_audit
from .build import OUT, PANELS


def run():
    usage = menu_use.assess(interactive.RESULT / "strict")
    quote_answer_audit.run("strict")
    source = study.read(OUT / "source-build.json")
    passive = study.read(offline.OUT / "strict/all-results.json")
    menu = study.read(interactive.RESULT / "strict/results.json")
    actual = study.read(interactive.RESULT / "strict/evaluator/scored.json")
    paired = study.read(offline.OUT / "strict/evaluator/all-scored.json")
    matched = {(r["id"], r["panel"], r["tier"]) for r in actual}
    compare = [r for r in paired if (r["id"], r["panel"], r["tier"]) in matched]
    facts = study.read(OUT / "evaluator/summary.json")
    counts = facts["counts"]["strict/pooled"]
    files = facts["stats"]["strict/pooled/files"]
    aggregate = source["combined"]
    lines = [
        "# What the library gains from recognizing document structure",
        "",
        f"Three unfamiliar workspaces contributed {aggregate['files']:,} file entries and "
        f"{aggregate['uniqueRevisions']:,} distinct original file revisions. "
        f"The common parsers recovered content from {aggregate['readable']:,} entries. "
        "The two open-weight readers are Qwen2.5 1.5B and 7B. Each comparison uses the same "
        "questions and a 1,900-token source allowance.",
        "",
        f"Across {counts['total']} questions in the source-disjoint analysis, verified operations were issued "
        f"on {counts['issued']}. Independent re-execution produced a value agreeing with the publisher and "
        f"associated with every required source on {counts['independentlyRecomputedAndTypedWithSources']}. "
        f"The structured reader's file-discovery difference against the strongest ordinary reader was "
        f"{files['agentVsBestPP']:+.1f} percentage points (95% interval {files['clusterCI95PP']}).",
        "",
        "## Returning evidence automatically",
        "",
        "The structured reader supplies a verified operation when it identifies the source and its operands. "
        "Otherwise it supplies the same short passages. The table reports printed-citation support, model "
        "tokens and measured lookup plus decoding time. Each model answered each question in the same sample.",
        "",
        "| Reader | Evidence | Supported / attempted | Mean input + output tokens | Mean seconds |",
        "|---|---|---:|---:|---:|",
    ]
    for tier in offline.MODELS:
        for arm, v in passive["groups"][tier].items():
            lines.append(
                f"| {tier} | {arm} | {v['fullySupported']}/{v['n']} | "
                f"{v['meanModelInputTokens']:.0f} + {v['meanModelOutputTokens']:.0f} | "
                f"{v['meanRetrievalAndAnswerSeconds']:.2f} |"
            )
    lines.append("")
    for tier in offline.MODELS:
        effect = passive["paired"][tier]["metrics"]["supported"]
        lo, hi = effect["percentile95"]
        lines.append(
            f"- {tier.capitalize()} model, difference against the stronger ordinary control "
            f"{100 * effect['difference']:+.1f} percentage points, 95% scenario-cluster interval "
            f"{100 * lo:+.1f} to {100 * hi:+.1f}."
        )
    lines += [
        "",
        "## Letting the agent choose how to read",
        "",
        "Both menus start with identical hits. Both can open nearby text or a short whole file. The extended "
        "menu advertises local context or eligible table calculations. The following static controls use the "
        "exact same subset. Menu time starts with the initial hits in hand, includes preparing the offers and "
        "all agent calls, and excludes the common initial search. Static times here cover model answering.",
        "",
        "| Reader | Mode | Supported / attempted | Mean input + output tokens | Median seconds |",
        "|---|---|---:|---:|---:|",
    ]
    menu_intervals = []
    for tier in offline.MODELS:
        for arm in ("flat190", "near190"):
            rows = [r for r in compare if r["tier"] == tier and r["arm"] == arm]
            assert len(rows) == menu[tier]["read"]["n"]
            lines.append(
                f"| {tier} | static {arm} | {sum(r['supported'] for r in rows)}/{len(rows)} | "
                f"{statistics.mean(r['tokensIn'] for r in rows):.0f} + "
                f"{statistics.mean(r['tokensOut'] for r in rows):.0f} | "
                f"{statistics.median(r['seconds'] for r in rows):.2f} |"
            )
        for arm in ("read", "source"):
            v = menu[tier][arm]
            lines.append(
                f"| {tier} | {arm} menu | {v['supported']}/{v['n']} | {v['meanInput']:.0f} + "
                f"{v['meanOutput']:.0f} | {v['medianSeconds']:.2f} |"
            )
        lo, hi = menu[tier]["paired95PP"]
        diff = 100 * (menu[tier]["source"]["supported"] - menu[tier]["read"]["supported"]) / menu[tier]["read"]["n"]
        menu_intervals.append(
            f"- {tier.capitalize()} model, extended-menu effect {diff:+.1f} percentage points, "
            f"95% scenario-cluster interval {lo:+.1f} to {hi:+.1f}."
        )
    lines += ["", *menu_intervals, ""]
    for tier in offline.MODELS:
        group = usage[tier + "/source"]
        calc = group["actions"]["calculate"]
        lines.append(
            f"- {tier.capitalize()} model, a calculation was available on {calc['available']}/"
            f"{group['trajectories']} questions. It requested one {calc['chosen']} times, executed "
            f"{calc['executed']} and cited its output {calc['citedFollowup']} times."
        )
    lines += [
        "",
        "A follow-up citation means the model named a handle returned by that action. The separate answer "
        "assessment checks whether the cited material actually supports its claims. "
        "[Every offered and selected action](../workspace-chooser/strict/usage-by-action.json)",
        "",
    ]
    seconds = sum(study.read(OUT / p / "serving-complete.json")["catalogWallSeconds"] for p in PANELS)
    timing = passive["paired"]["all"]["metrics"]["retrievalAndAnswerSeconds"]
    delta, upper = timing["difference"], timing["percentile95"][1]
    break_even = (
        f"At this query mix the observed savings would repay that particular build step in about "
        f"{math.ceil(seconds / -delta):,} queries."
        if delta < 0 and upper < 0
        else "These timings do not establish a positive amortization rate against the faster ordinary option."
    )
    lines += [
        "## Build cost and scope",
        "",
        f"Constructing the extra catalog from the parsed originals took {seconds:.2f} seconds across the three "
        f"workspaces. {break_even} Common parsing, OCR, embeddings and storage are additional. The runs used "
        "the same Mac under concurrent load. Cloud prices and production latency remain unmeasured.",
        "",
        "A fully supported answer must answer the question, cite valid excerpts, cover every mapped required "
        "source and earn full support from a blinded local 7B judge. The independent variable is how agents "
        "receive and use evidence in these simulated workplace libraries. The judge shares a family with both "
        "readers. A historical source audit found that this judge could credit a response containing only "
        "“sufficient” when the source supplied the right number. These figures are automated estimates. "
        "Independent checks of the answer text, including the numerical result and its scope, are necessary for "
        "a deployment claim. Evidence for other genres and independent model families needs separate replication. "
        "The [named-quotation audit](../workspace-quote-answers/strict/results.json) compares what each candidate "
        "actually says with the original cited sentence on eligible questions.",
        "",
        "[Independent checks on the answer scores](answer-audit.md) · [Source coverage](source-build.md) · "
        "[All retrieval arms](evaluator/summary.json) · "
        "[Static model answers](../workspace-offline/strict/all-readout.md) · "
        "[Agent choices](../workspace-chooser/strict/readout.md)",
        "",
    ]
    (OUT / "readout.md").write_text("\n".join(lines))


if __name__ == "__main__":
    run()
