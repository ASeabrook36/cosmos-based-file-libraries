"""Write a side-by-side handoff from the verified independent passage-control studies."""

from . import study
from .raw_prepare import PANELS
from .reader_validity import summarize as validity


def table_row(values):
    return "| " + " | ".join(map(str, values)) + " |"


def report():
    labels = {
        "flat": "Passage 190",
        "nearby": "Passage 190 with two nearby fragments",
        "structure": "Full structure",
        "adaptive": "Adaptive reader",
        "raw425": "Passage 425",
        "raw425_neighbor": "Passage 425 with full neighbor",
        "raw_multiscale": "Short and long raw passages",
    }
    panels = {
        "primary": "Original mixed library",
        "unscoped": "Independent whole-library questions",
        "external-b-scoped": "Independent named-file questions",
    }
    body = [
        "# Stronger passage baselines",
        "",
        "The full structural reader competed with three passage-only indexes under the same 900-token ceiling. "
        "The competitors returned a large passage, a large passage with the better-matching adjacent passage, "
        "or a mix of short and long passages. They used the same local MiniLM encoder, BM25 index, original "
        "source lines, answer instructions and two model tiers as the structural reader.",
        "",
        "The first panel was a post hoc stress test. The raw controls were then frozen before their developer "
        "opened the two independent panels. Every 425-token passage includes its entire source content in the "
        "lexical index and in the pooled embedding. Known-file comparisons use actual ranks within the one "
        "confirmed file after removing its title from the query.",
        "",
    ]
    for panel in PANELS:
        p = study.root_for("raw-" + panel)
        d = study.read(p / "raw-comparison.json")
        warm = study.read(p / "raw-warm.json")["metrics"]
        body.extend(
            [
                f"## {panels[panel]}",
                "",
                f"{d['documents']} files and {d['questions']} questions. "
                "Each answer was independently graded for correctness and supporting citations. "
                "Questions with no official source coordinates still contribute to the native answer results.",
                "",
                table_row(
                    [
                        "Reader",
                        "Luna supported",
                        "Sol supported",
                        "All keyed quotes visible",
                        "Source tokens, mean",
                        "Warm local lookup, median ms",
                        "Standalone vectors",
                    ]
                ),
                table_row(["---", *["---:"] * 6]),
            ]
        )
        for a, x in d["sourceExposure"].items():
            lu = d["metrics"]["luna/" + a]
            so = d["metrics"]["sol/" + a]
            w = warm.get(a)
            body.append(
                table_row(
                    [
                        labels[a],
                        f"{lu['fullySupported']}/{lu['n']}",
                        f"{so['fullySupported']}/{so['n']}",
                        f"{x['allKeyedEvidence']}/{x['keyedQuestions']}",
                        f"{x['meanTokens']:.0f}",
                        f"{w['p50']:.2f}" if w else "—",
                        f"{w['standaloneVectors']:,}" if w else "—",
                    ]
                )
            )
        body.extend(
            [
                "",
                "Paired fully supported answers, structural reader against each stronger passage control",
                "",
                table_row(
                    [
                        "Comparator",
                        "Structure wins",
                        "Structure losses",
                        "Difference, percentage points",
                        "95% cluster interval",
                    ]
                ),
                table_row(["---", *["---:"] * 4]),
            ]
        )
        for base in ("raw425", "raw425_neighbor", "raw_multiscale"):
            v = d["paired"]["structure vs " + base]
            lo, hi = v["pairedClusterBootstrap95PP"]
            body.append(
                table_row([labels[base], v["wins"], v["losses"], f"{v['gainPP']:+.1f}", f"{lo:+.1f} to {hi:+.1f}"])
            )
        body.extend(
            [
                "",
                f"[Paired outcomes, family breakdowns, token receipts and source scope]({p.name}/raw-comparison.json)",
                "",
            ]
        )
        curve = study.read(p / "passage-source-budget-curve.json")["summary"]
        small = study.read(p / "tight-source-controls.json")["summary"]
        body.extend(
            [
                "A separate source-only budget stress test used the original hybrid scores. At 300 rendered tokens, "
                f"the 190-token passage index returned all keyed evidence on {small['flat190/300']['allEvidence']} "
                f"questions, the structural index on {small['structure/300']['allEvidence']}, and the "
                f"long/short multiscale control on {curve['raw_multiscale/300']['allEvidence']}. "
                f"The denominator is {small['structure/300']['keyedQuestions']} questions with source coordinates. "
                "These extra budgets were examined after the 900-token exposure results.",
                "",
                f"[Source coverage budget curve]({p.name}/passage-source-budget-curve.json) · "
                f"[Fine-grained passage controls]({p.name}/tight-source-controls.json)",
                "",
            ]
        )
        if panel == "external-b-scoped":
            sens = validity("b")
            body.extend(
                [
                    "An independent source-only review checked the sixteen public-service question keys. "
                    f"Excluding {len(sens['excluded'])} invalid or underspecified items leaves "
                    f"{sens['included']} of {sens['allQuestions']} questions. The other 32 are retained. "
                    "The main results above continue to include every question.",
                    "",
                    table_row(["Reader", "Luna fully supported", "Sol fully supported"]),
                    table_row(["---", "---:", "---:"]),
                ]
            )
            for a in ("flat", "nearby", "raw425", "raw425_neighbor", "raw_multiscale", "structure"):
                lu, so = [sens["metrics"][t + "/" + a] for t in ("luna", "sol")]
                body.append(
                    table_row(
                        [
                            labels[a],
                            f"{lu['fullySupported']}/{lu['questions']}",
                            f"{so['fullySupported']}/{so['questions']}",
                        ]
                    )
                )
            body.extend(["", f"[Independent key sensitivity]({p.name}/public-key-validity-sensitivity.json)", ""])
    body.extend(
        [
            "## Independent index cost",
            "",
            "On the independent 30-file library, two reversed-order runs rebuilt the exact index strings "
            "with a fresh local MiniLM embedding cache each time. All reconstructed embeddings agreed with "
            "the archived index vectors to cosine similarity above 0.99999. The build time covers FTS5 and "
            "dense indexing after the strings are prepared. The local byte count includes committed FTS5 "
            "pages and float32 vectors.",
            "",
            table_row(["Reader", "Local FTS5 and vector MB", "First cold build, s", "Second cold build, s"]),
            table_row(["---", "---:", "---:", "---:"]),
        ]
    )
    intake = study.read(study.RECORDS / "reader-index-footprint-unscoped.json")
    for k, label in (
        ("flat190", "Passage 190"),
        ("raw425", "Passage 425"),
        ("raw_multiscale", "Short and long passages"),
        ("structure", "Full structure"),
    ):
        size = intake["standalone"][k]["combinedFTS5AndVectorBytes"] / 1_000_000
        times = [f"{v['hybridBuildSeconds']:.1f}" for v in intake["coldBuildTrials"][k]]
        body.append(table_row([label, f"{size:.2f}", *times]))
    union = intake["standalone"]["raw_multiscale_plus_structure"]["combinedFTS5AndVectorBytes"] / 1_000_000
    body.extend(
        [
            "",
            f"Running both structural and multiscale lookup requires {union:.2f} MB of these local index "
            "components before source files, locator metadata, graph edges or ANN infrastructure. "
            "[Measured local indexes and build receipts](reader-index-footprint-unscoped.json)",
            "",
            "## Reading the measures",
            "",
            "The paired differences keep both model answers together for each question. For published B they also "
            "keep questions from the same source file together. Intervals resample within source family. The detailed "
            "results give a sensitivity estimate grouping questions by their referenced document sets in the unscoped "
            "libraries. Native runtime across receipt-reuse waves can reflect service load.",
            "",
            "Vector counts are estimates for deploying each strategy alone. They exclude original text, lexical "
            "storage, metadata, and vector-index overhead. The warm search timing uses serial requests on a shared "
            "machine and checks that each lookup reproduces the frozen source packet. No Azure request-unit or "
            "production dollar costs were measured.",
            "",
        ]
    )
    return "\n".join(body)


if __name__ == "__main__":
    target = study.RECORDS / "strong-passage-controls.md"
    content = report()
    if target.exists():
        assert content == target.read_text()
    else:
        target.write_text(content)
    print(target)
