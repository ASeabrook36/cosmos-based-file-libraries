"""Write a human-readable source-preservation and supported-answer comparison after both trial replays."""

from . import study
from .append_finance import audit
from .append_prepare import PANELS
from .raw_report import table_row
from .reader_validity import summarize as validity


def report():
    b = [
        "# Returning additional evidence at a fixed token limit",
        "",
        "The reader starts with an ordinary answer packet and shortens repeated source labels. "
        "It uses the resulting space to include additional original excerpts from the structural ranking. "
        "It checks the actual token count and retains the exact original text and source coordinates "
        "of every seeded excerpt. If no additional source fits, it returns the original packet byte for byte.",
        "",
        "Two comparisons start from independent seeds. One uses the document-structure reader. The other uses "
        "the strongest general-purpose passage control tested here, which ranks both 125- and 425-token passages. "
        "Both models use their original answer instructions. Identical prompts reuse the same recorded answers. "
        "Two blind reviews score each distinct case, with disagreement sent to a third reviewer.",
        "",
    ]
    for panel in PANELS:
        p = study.root_for("append-" + panel)
        d = study.read(p / "append-comparison.json")
        finance = audit(panel, True)
        study.write_once(p / "finance-citations.json", finance)
        ablations = study.read(p / "append-strict-controls.json")
        title = "Whole-library search" if panel == "unscoped" else "Search within a named published file"
        b.extend(
            [
                f"## {title}",
                "",
                f"{d['questions']} questions, {d['documents']} documents. "
                f"{d['logicalAnswers']} logical answers traced to {d['uniqueThreadsIncludingParents']} distinct "
                f"native answering sessions. This stage used {d['physicalAnswerSessions']} new answering sessions.",
                "",
                table_row(["Reader", "Luna supported", "Sol supported", "Mean evidence tokens", "All keyed evidence"]),
                table_row(["---", "---:", "---:", "---:", "---:"]),
            ]
        )
        for seed, label in (("structure", "Structural"), ("raw_multiscale", "Multiscale passages")):
            s = d["seeds"][seed]
            for a, variant, field in (
                (seed, "seed", "allEvidenceBefore"),
                (seed + "_append", "expanded", "allEvidenceAfter"),
            ):
                lu, so = (d["metrics"][t + "/" + a] for t in ("luna", "sol"))
                b.append(
                    table_row(
                        [
                            label + ", " + variant,
                            f"{lu['fullySupported']}/{lu['n']}",
                            f"{so['fullySupported']}/{so['n']}",
                            f"{lu['meanEvidenceTokens']:.0f}",
                            f"{s['counts'][field]}/{s['counts']['coordinateKeyedQuestions']}",
                        ]
                    )
                )
        b.extend(
            [
                "",
                "Individual answer results can change despite exact preservation of source evidence. "
                "The paired differences keep both model outputs together for each question. The named-file "
                "interval also keeps the questions from each file together.",
                "",
                table_row(["Seed", "Expansion wins", "Expansion losses", "Difference, pp", "95% cluster interval, pp"]),
                table_row(["---", "---:", "---:", "---:", "---:"]),
            ]
        )
        for seed, label in (("structure", "Structural"), ("raw_multiscale", "Multiscale passages")):
            v = d["paired"][seed]
            lo, hi = v["pairedClusterBootstrap95PP"]
            b.append(table_row([label, v["wins"], v["losses"], f"{v['gainPP']:+.1f}", f"{lo:+.1f} to {hi:+.1f}"]))
        b.extend(
            [
                "",
                "A mechanical control capped each expanded packet at its own seed’s actual rendered length. "
                "Both supplemental rankings used the same formatter, source checks and header rules.",
                "",
                table_row(
                    ["Original seed", "Original exposure", "Structural supplemental rank", "Raw supplemental rank"]
                ),
                table_row(["---", "---:", "---:", "---:"]),
            ]
        )
        for seed, label in (("structure", "Structural"), ("raw_multiscale", "Multiscale passages")):
            stats = ablations["summary"][seed]
            b.append(
                table_row(
                    [label]
                    + [
                        f"{stats[k]['allKeyedEvidence']}/{stats[k]['keyedQueries']}"
                        for k in ("seed", "structureRankAtSeedLength", "rawRankAtSeedLength")
                    ]
                )
            )
        b.extend(
            [
                "",
                f"The source audit covered all {finance['financialFiles']} financial files and "
                f"{finance['distinctSourceDataRows']} distinct physical data rows in this panel. "
                "The file projections use pipe-delimited tables without a Markdown alignment row. "
                "The frozen parser classified zero rows as table rows. Manual source annotations map "
                "each financial row to its own date, metric, unit and subgroup lines. A question may "
                "only need part of that context.",
                "",
                table_row(["Reader", "Row occurrences", "Without complete column headers", "Without full context"]),
                table_row(["---", "---:", "---:", "---:"]),
            ]
        )
        for arm, label in (
            ("structure", "Structural"),
            ("structure_append", "Structural, expanded"),
            ("raw_multiscale", "Multiscale"),
            ("raw_multiscale_append", "Multiscale, expanded"),
        ):
            o = finance["counts"]["financeQuestions/" + arm]
            b.append(table_row([label, o["rowOccurrences"], o["rowsMissingColumns"], o["rowsMissingContext"]]))
        n = d["seeds"]["raw_multiscale"]["timeMs"]
        struct_ms = d["seeds"]["structure"]["timeMs"]["augmentationMs"]["p50"]
        b.extend(
            [
                "",
                f"Multiscale expansion added a median {n['additionalStructureRankMs']['p50']:.2f} ms for structural "
                f"ranking and {n['augmentationMs']['p50']:.2f} ms for allocation. Starting from the structural "
                f"seed reused its ranking and added a median {struct_ms:.2f} ms for allocation. "
                "The quality trials reused identical answer receipts, so their model latency also reflects "
                "load at the time each stored answer was produced.",
                "",
                f"[Blind grades and usage]({p.name}/append-comparison.json) · "
                f"[Independent source audit and explicit citation ranges]({p.name}/finance-citations.json) · "
                f"[Equal-length and raw-ranking controls]({p.name}/append-strict-controls.json)",
                "",
            ]
        )
        if panel == "external-c-scoped":
            sens = validity("c")
            b.extend(
                [
                    "An independent source-only review checked all sixteen public-service question keys. "
                    f"Excluding {len(sens['excluded'])} invalid or underspecified items leaves "
                    f"{sens['included']} of {sens['allQuestions']} questions. The other 32 are retained.",
                    "",
                    table_row(["Reader", "Luna supported on sensitivity set", "Sol supported on sensitivity set"]),
                    table_row(["---", "---:", "---:"]),
                ]
            )
            for arm in ("structure", "structure_append", "raw_multiscale", "raw_multiscale_append"):
                lu, so = [sens["metrics"][t + "/" + arm] for t in ("luna", "sol")]
                label = arm.replace("raw_multiscale", "Multiscale").replace("structure", "Structural")
                b.append(
                    table_row(
                        [
                            label.replace("_append", ", expanded"),
                            f"{lu['fullySupported']}/{lu['questions']}",
                            f"{so['fullySupported']}/{so['questions']}",
                        ]
                    )
                )
            b.extend(["", f"[Independent key sensitivity]({p.name}/public-key-validity-sensitivity.json)", ""])
    b.extend(
        [
            "## Scope",
            "",
            "The transfer test for the append implementation was the unopened published panel C. "
            "The independent whole-library materials had been opened previously for the passage control. "
            "The exact-seed-length and raw-ranking comparisons were added after reviewing initial source exposure. "
            "They measure verified text visible to the model. Only the native comparison above measures supported "
            "answers. Actual model usage includes Codex context overhead. All search and ingest ran locally, with "
            "included Codex quota for answering and blind grading.",
            "",
        ]
    )
    return "\n".join(b)


if __name__ == "__main__":
    path = study.RECORDS / "source-preserving-expansion.md"
    content = report()
    if path.exists():
        assert path.read_text() == content
    else:
        path.write_text(content)
    print(path)
