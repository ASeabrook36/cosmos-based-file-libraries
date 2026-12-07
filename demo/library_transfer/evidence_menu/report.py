"""Render the verified per-panel supported answers, uncertainty and full source-selection costs."""

from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row

LABELS = {
    "flat": "Passages (190 tokens)",
    "nearby": "Passages with adjacent text",
    "structure": "Structural reader",
    "raw425": "Passages (425 tokens)",
    "raw425_neighbor": "Passages with full neighbor",
    "raw_multiscale": "Short and long passages",
    "menu_rank": "Ranked affordable ranges",
    "menu_preview": "Agent sees literal previews",
    "menu_notes": "Agent sees ingestion descriptions",
}


def render():
    body = [
        "# Choosing source ranges for a library question",
        "",
        "At ingestion, a model wrote short search descriptions tied to original source ranges. At query time, "
        "the service combined these descriptions, original text and ordinary passage matches to rank 18 options. "
        "We compared three ways to deliver source evidence from this same list. The service could return the first "
        "affordable ranges itself. Alternatively, a separate Luna turn chose up to six ranges after seeing either "
        "literal previews or generated descriptions. Both displays offered the same prices, order, locations and "
        "per-item preview length. Each answering model received original source text with its file and line addresses.",
        "",
    ]
    for panel, title in (("primary", "Original mixed library"), ("unscoped", "Independent whole-library questions")):
        root = study.root_for("menu-" + panel)
        data = study.read(root / "menu-strong-comparison.json")
        bound = study.read(root / "menu-bound.json")
        ingest = data["ingest"]
        counts = ingest["catalogueProviderTokens"]
        body.extend(
            [
                f"## {title}",
                "",
                f"{data['documents']} files, {data['questions']} questions, two answering models. "
                f"An exhaustive offline check found an affordable combination covering every keyed source quote for "
                f"{bound['completeWithFeasibleSelection']}/{bound['keyed']} questions. "
                "A real selector still had to identify the right combination.",
                "",
                table_row(
                    [
                        "Reader",
                        "Luna supported",
                        "Sol supported",
                        "All keyed quotes visible",
                        "Original evidence tokens, mean",
                        "Menu tokens, mean",
                    ]
                ),
                table_row(["---", *(["---:"] * 5)]),
            ]
        )
        metrics = data["metrics"]
        for a, label in LABELS.items():
            lu, so = metrics["luna/" + a], metrics["sol/" + a]
            ex = data["strictSourceExposure"][a]
            body.append(
                table_row(
                    [
                        label,
                        f"{lu['supported']}/{lu['queries']}",
                        f"{so['supported']}/{so['queries']}",
                        f"{ex['complete']}/{ex['keyed']}",
                        lu["meanOriginalEvidenceTokens"],
                        lu["meanMenuTokensForSelector"],
                    ]
                )
            )
        body.extend(
            [
                "",
                "Paired differences in fully supported answers. The confidence interval resamples questions "
                "within document families and keeps the two models for each question together.",
                "",
                table_row(["Change", "Wins", "Losses", "Difference, percentage points", "95% interval"]),
                table_row(["---", *(["---:"] * 4)]),
            ]
        )
        for a, b in (
            ("menu_notes", "menu_preview"),
            ("menu_notes", "menu_rank"),
            ("menu_preview", "menu_rank"),
            ("menu_rank", "raw_multiscale"),
            ("menu_rank", "flat"),
            ("menu_rank", "nearby"),
        ):
            v = data["paired"][a + " vs " + b]
            lo, hi = v["pairedClusterBootstrap95PP"]
            body.append(
                table_row(
                    [
                        LABELS[a] + " vs " + LABELS[b],
                        v["wins"],
                        v["losses"],
                        f"{v['gainPP']:+.1f}",
                        f"{lo:+.1f} to {hi:+.1f}",
                    ]
                )
            )
        body.extend(
            [
                "",
                "Mean provider tokens include both agent turns when a selector ran. The latency column adds "
                "measured native turns and local retrieval for each question, then takes the median. Baselines "
                "and menu stages ran under different service loads.",
                "",
                table_row(
                    [
                        "Reader",
                        "Luna total provider tokens",
                        "Sol total provider tokens",
                        "Luna seconds",
                        "Sol seconds",
                        "Local lookup and open ms",
                    ]
                ),
                table_row(["---", *(["---:"] * 5)]),
            ]
        )
        for a in ("flat", "raw_multiscale", "menu_rank", "menu_preview", "menu_notes"):
            lu, so = metrics["luna/" + a], metrics["sol/" + a]
            body.append(
                table_row(
                    [
                        LABELS[a],
                        f"{lu['meanWholeProviderTokens']:,.0f}",
                        f"{so['meanWholeProviderTokens']:,.0f}",
                        lu["medianSequentialModelAndRetrievalSeconds"],
                        so["medianSequentialModelAndRetrievalSeconds"],
                        lu["medianLookupAndOpenMs"],
                    ]
                )
            )
        body.extend(
            [
                "",
                f"The three catalogue-backed methods shared {ingest['catalogueGenerationCalls']} ingestion calls "
                f"with {counts['input_tokens']:,} input tokens ({counts['cached_input_tokens']:,} cached) and "
                f"{counts['output_tokens']:,} output tokens. The local menu added "
                f"{ingest['additionalMenuIndexedRanges']:,} source-range vectors. Building those extra "
                f"range indexes with a shared vector cache took "
                f"{ingest['localMenuIndexBuildMsWithSharedCache'] / 1000:,.1f} s.",
                "",
                f"[Paired results, ingest amortization and receipts]({root.name}/menu-strong-comparison.json) · "
                f"[Source feasibility]({root.name}/menu-bound.json)",
                "",
            ]
        )
    body.extend(
        [
            "Both evaluations are exploratory for this menu design. Their existing retrieval results were known "
            "when this test was proposed. The answer prompts, agent option lists and judging criteria were fixed "
            "before the menu answers were collected. The original sources are the only citable evidence. "
            "All paid-service cost conversions and Cosmos request-unit estimates are outside this local experiment.",
            "",
        ]
    )
    dest = study.RECORDS / "choosing-evidence-ranges.md"
    text = "\n".join(body)
    if dest.exists():
        assert dest.read_text() == text
    else:
        dest.write_text(text)
    print(dest)


if __name__ == "__main__":
    render()
