"""Write the source-screen result and both independent denominators for the single-return candidate."""

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for
from demo.library_transfer.eval.raw_report import table_row

from . import transfer

LABELS = {
    "ranked_with_notes": "Rank original ranges using search descriptions",
    "same_ranges_source_index": "Rank the same ranges using literal source",
    "flat_at_ranked_tokens": "190-token passages, matched budget",
    "nearby_at_ranked_tokens": "Passages with neighboring text, matched budget",
    "wide_at_ranked_tokens": "425-token passages, matched budget",
    "multiscale_at_ranked_tokens": "Short and long passages, matched budget",
}


def render():
    gate = study.RECORDS / "menu-transfer-promotion.json"
    wait_for(gate)
    result = study.read(gate)
    body = [
        "# Do ingestion descriptions find more evidence in unfamiliar libraries?",
        "",
        "On two standalone whole libraries, the reader ranked short source ranges using both original text and "
        "descriptions generated during ingestion. It returned up to six affordable original excerpts immediately. "
        "The strongest controls changed only the indexed text of the same ranges, or combined raw short and long "
        "passages under the exact token allowance the candidate used for each question.",
        "",
        "All source locations, retrieval code, questions, comparisons and the promotion rule were locked before "
        "either new candidate result was seen. Source sufficiency counts below have two independent definitions. "
        "The original keys sometimes omitted source coordinates. The second source-only audit separately located "
        "complete proofs and their alternatives. Each denominator is the number of questions with a usable key.",
        "",
    ]
    for p in transfer.PANELS:
        out = study.root_for("menu-transfer-" + p)
        for f in (
            "source-coverage.json",
            "independent-proof-coverage.json",
            "single-return-cost.json",
            "single-return-mcp.json",
        ):
            wait_for(out / f)
        official = study.read(out / "source-coverage.json")
        independent = study.read(out / "independent-proof-coverage.json")
        costs = study.read(out / "single-return-cost.json")
        body.extend(
            [
                f"## {p.upper()}",
                "",
                f"{official['docs']} files and {official['questions']} whole-library questions.",
                "",
                table_row(
                    [
                        "Source delivery",
                        "Original keys complete",
                        "Independent proofs complete",
                        "Original tokens, mean",
                    ]
                ),
                table_row(["---", "---:", "---:", "---:"]),
            ]
        )
        for a, title in LABELS.items():
            orig, proof = official["source"][a], independent["source"][a]
            body.append(
                table_row(
                    [
                        title,
                        f"{orig['complete']}/{orig['keyed']}",
                        f"{proof['complete']}/{proof['keyed']}",
                        orig["meanSourceTokens"],
                    ]
                )
            )
        full = study.read(out / "full-budget-source-controls.json")["summary"]
        for a, label in (
            ("flat", "190-token passages"),
            ("nearby", "Passages with nearby text"),
            ("raw425", "425-token passages"),
            ("raw425_neighbor", "425-token passages with a full neighbor"),
            ("raw_multiscale", "Short and long passages"),
        ):
            item = full[a]
            x, y = item["original"], item["independent"]
            body.append(
                table_row(
                    [
                        label + " at the full 900-token cap",
                        f"{x['complete']}/{x['keyed']}",
                        f"{y['complete']}/{y['keyed']}",
                        item["meanTokens"],
                    ]
                )
            )
        body.extend(
            [
                "",
                "Paired gains and losses show when the description-based index supplied all the evidence on a "
                "question and the comparison did not, and vice versa.",
                "",
                table_row(["Control", "Original key gains / losses", "Independent proof gains / losses"]),
                table_row(["---", "---:", "---:"]),
            ]
        )
        for a in transfer.PRIMARY:
            orig = official["paired"][a]
            proof = independent["paired"][a]
            body.append(
                table_row([LABELS[a], f"{orig['wins']} / {orig['losses']}", f"{proof['wins']} / {proof['losses']}"])
            )
        rank = costs["summary"]["ranked_single"]
        multi = costs["summary"]["raw_multiscale"]
        raw_size = costs["standalone"]["raw_multiscale"]["combinedFTS5AndVectorBytes"] / 1e6
        rank_size = costs["standalone"]["ranked_single"]["combinedFTS5AndVectorBytes"] / 1e6
        usage = study.read(study.root_for(p + "-catalogue-ingest") / "usage.json")
        tokens = sum(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in usage)
        body.extend(
            [
                "",
                f"At a common 900-token ceiling, serial warm local lookup took {rank['p50']:.2f} ms at the "
                f"median for ranked ranges and {multi['p50']:.2f} ms for mixed raw passages. "
                f"Their FTS5 and vector indexes used {rank_size:.2f} and {raw_size:.2f} MB, respectively. "
                f"Creating the catalogue took {len(usage)} model calls and {tokens:,} total provider tokens.",
                "",
                f"[Frozen source results]({out.name}/source-coverage.json) · "
                f"[Independent complete proofs]({out.name}/independent-proof-coverage.json) · "
                f"[Serving speed and storage]({out.name}/single-return-cost.json)",
                "",
            ]
        )
    verdict = "passed" if result["eligibleForNativeConfirmation"] else "did not pass"
    body.extend(
        [
            "## Preregistered decision",
            "",
            "Across the 63 questions with independently located complete proofs, description-ranked ranges covered "
            "41 at roughly 671 original tokens a question. The same raw ranges indexed without the notes covered 35, "
            "and matched-budget short/long passages covered 38. At the full 900-token ceiling, 425-token passages, "
            "425-token passages with their neighbors, and mixed short/long passages each covered 42. The source "
            "result points to a context-size tradeoff. Measured answering accuracy and amortized costs determine "
            "whether that tradeoff is worthwhile.",
            "",
            f"The source candidate **{verdict}** its prespecified screen. "
            "The rule required a positive pooled original-key gain against both primary controls and at most "
            "one net loss on each panel against either control. All answers, including questions missing a "
            "source-coordinate key, belong in the separate native correctness and citation test.",
            "",
            "[Frozen study design](menu-transfer-preregistration.json) · "
            "[Paired promotion decision](menu-transfer-promotion.json)",
            "",
        ]
    )
    stage = study.RECORDS / "ingestion-description-transfer.md"
    value = "\n".join(body)
    if stage.exists():
        assert stage.read_text() == value
    else:
        stage.write_text(value)
    print(stage)


if __name__ == "__main__":
    render()
