"""Join the frozen model-use study and its transport sensitivities to the production handoff."""

import json
from collections import Counter
from statistics import mean, median

from demo.library_transfer.eval.raw_report import table_row


def read(path):
    return json.loads(path.read_text())


def model_section(record_root):
    native = record_root / "mixed-mcp-native"
    report = read(native / "outcomes.json")
    meter = read(native / "transport-and-behavior.json")
    first = read(record_root / "mixed-mcp-first" / "outcomes.json")
    first_answers = read(record_root / "mixed-mcp-first" / "answers.json")
    direct = read(native / "real-server-error-replay.json")
    flexible = read(native / "flexible-source-replay.json")
    rows = meter["rows"]
    md = [
        "",
        "## Did the compact tools improve answers?",
        "",
        "Sixteen fresh, named-file questions covered four privacy policies, four nondisclosure agreements and "
        "eight Social Security and Veterans Affairs pages. Two models received the identical opening evidence "
        "with detailed or compact MCP tools and up to two additional actions. Each action could open at most 380 "
        "original tokens. Ordinary passage search with nearby text could spend the full 1,200-token limit in one "
        "response. Each answer had to be correct and supported by what that model actually received. Two blind "
        "reviews of all 96 answers were followed by nine third-review adjudications.",
        "",
        table_row(
            [
                "Model and reader",
                "Supported / 16",
                "Correct / 16",
                "Mean original tokens",
                "Mean visible tokens, first use / amortized",
                "Mean provider input, gross / uncached",
                "Mean output",
                "Median native seconds",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for tier in ("luna", "sol"):
        for arm in ("nearby", "detailed", "compact"):
            item = report["metrics"][tier + "/" + arm]
            cases = [r for r in rows if r["tier"] == tier and r["arm"] == arm]
            md.append(
                table_row(
                    [
                        tier.title() + " · " + arm,
                        item["supported"],
                        item["correct"],
                        round(item["sourceTokens"]),
                        f"{mean(r['oneUseVisible'] for r in cases):,.0f} / "
                        f"{mean(r['amortizedVisible'] for r in cases):,.0f}",
                        f"{item['grossInput']:,.0f} / {item['uncachedInput']:,.0f}",
                        round(item["output"]),
                        f"{item['medianSeconds']:.1f}",
                    ]
                )
            )
    md.extend(
        [
            "",
            "Visible tokens include the issued prompt, SDK replies and tool arguments. First use charges one "
            "copy of the schemas and instructions. The amortized calculation spreads setup over 16 questions. "
            "Provider input includes the Codex runtime and previously supplied context on later turns. The table "
            "reports the accepted trials and elapsed time across their transport retries. Forty-one attempts "
            "recorded provider rate limits, particularly affecting Luna. The local stdio timings above measure "
            "retrieval and transport independently of that wait.",
            "",
        ]
    )
    for comp in ("detailed", "nearby"):
        c = report["comparisons"][comp]
        lo, hi = c["pairedClusterBootstrap95PP"]
        md.append(
            f"Against {comp}, compact had {c['wins']} supported-answer gains and {c['losses']} losses across "
            f"32 paired model/questions. The change was {c['gainPP']:+.2f} percentage points "
            f"(95% file-cluster bootstrap {lo:+.2f} to {hi:+.2f})."
        )
        md.append("")
    md.extend(
        [
            "On the ten questions with responsive source keys, ordinary, detailed and compact scored 10, 6 and 5 "
            "for Luna, and 8, 8 and 8 for Sol. Three keys received independent source verification and a study author "
            "reviewed the other thirteen before answers or grades were complete. The primary result includes all 16.",
            "",
            "### Actual tool and retry costs",
            "",
            table_row(
                [
                    "Model and MCP interface",
                    "Successful original reads / option pages",
                    "Failed matched actions",
                    "Mean measured first-use wire tokens",
                ]
            ),
            table_row(["---", "---:", "---:", "---:"]),
        ]
    )
    for tier in ("luna", "sol"):
        for arm in ("detailed", "compact"):
            rr = [r for r in rows if r["tier"] == tier and r["arm"] == arm]
            kinds = sum((Counter(r["actionKinds"]) for r in rr), Counter())
            pages = kinds["option page"]
            wire = mean(
                r["initialTransport"]
                + r["followupTransport"]
                + r["firstUseTransport"]
                + r["incompleteAttemptSetupWire"]
                for r in rr
            )
            md.append(
                table_row(
                    [
                        tier.title() + " · " + arm,
                        f"{sum(kinds.values()) - pages} / {pages}",
                        sum(sum(r["errors"].values()) for r in rr),
                        f"{wire:,.0f}",
                    ]
                )
            )
    assert direct["counts"] == {"rejected by actual server": 7, "successful original read outside matched actions": 8}
    md.extend(
        [
            "",
            "The matched-action gate refused 15 detailed requests. Direct replay against the actual API "
            "rejected seven, all from Luna. Six supplied the wrong file identifier and one supplied a stale revision. "
            "The remaining eight were legitimate Sol requests for a different line inside the advertised region. "
            "All eight returned original evidence different from the fixed-anchor choices. Compact issued no invalid "
            "requests. The fixed-action comparison therefore understates the flexibility available to the real "
            "detailed interface.",
            "",
        ]
    )
    affected = [r for r in rows if r["tier"] == "sol" and r["arm"] == "nearby"]
    genuine = sum(r["rejectedNativeEpisodes"] for r in affected)
    first_sol = [a for a in first_answers if a["tier"] == "sol" and a["arm"] == "nearby"]
    assert first["replacedFirstOrdinary"] == 4 and first["supported"]["sol/nearby"] == 13
    md.extend(
        [
            f"The strict single-response protocol archived {genuine} completed Sol attempts that queried an empty tool "
            "inventory across four ordinary-control questions. These inventory requests returned no source content. "
            "Independently grading the first completed reply in those four cases still gave ordinary 13/16 on each "
            "model and the same 3 gains and 9 losses for compact. The other 92 grading cards were reused exactly.",
            "",
            table_row(
                ["Sol ordinary-control accounting", "Mean gross / uncached input", "Mean output", "Median seconds"]
            ),
            table_row(["---", "---:", "---:", "---:"]),
        ]
    )
    accepted = report["metrics"]["sol/nearby"]
    md.extend(
        [
            table_row(
                [
                    "Strict accepted response",
                    f"{accepted['grossInput']:,.0f} / {accepted['uncachedInput']:,.0f}",
                    round(accepted["output"]),
                    f"{accepted['medianSeconds']:.1f}",
                ]
            ),
            table_row(
                [
                    "First completed response",
                    f"{mean(a['usage']['input_tokens'] for a in first_sol):,.0f} / "
                    f"{mean(a['usage']['input_tokens'] - a['usage']['cached_input_tokens'] for a in first_sol):,.0f}",
                    round(mean(a["usage"]["output_tokens"] for a in first_sol)),
                    f"{median(a['elapsedMs'] / 1000 for a in first_sol):.1f}",
                ]
            ),
            table_row(
                [
                    "Every actual attempt",
                    f"{mean(a['allAttemptGrossInput'] for a in affected):,.0f} / "
                    f"{mean(a['allAttemptUncachedInput'] for a in affected):,.0f}",
                    round(mean(a["allAttemptOutput"] for a in affected)),
                    f"{median(a['allAttemptSeconds'] for a in affected):.1f}",
                ]
            ),
            "",
            "With all discovery exclusions charged, the Sol ordinary-control mean elapsed time was "
            f"{mean(a['allAttemptSeconds'] for a in affected):.1f} seconds. Provider counts come from completed native "
            "usage receipts. Excluded-attempt time uses the creation and final-write times of the original event log.",
            "",
            "### Optional line selection",
            "",
        ]
    )
    menu_extra = mean(r["flexible"] - r["short"] for r in flexible["menus"])
    sch = flexible["menus"][0]["newSchema"] - flexible["menus"][0]["oldSchema"]
    md.extend(
        [
            "The separate compact `html_flexible` surface lets a model select a displayed reading-view line using "
            "its short source reference. The reference keeps its file, revision and region. Original HTML byte ranges, "
            "worksheet addresses and Word locations identify the native source. Calling the same reference "
            "without the optional line returns its original default. Across all sixteen menus, showing the applicable "
            f"range added {menu_extra:.1f} visible tokens on average and {sch} one-time schema tokens. All eight Sol "
            "line choices reopened identical text, ranges and revisions over real stdio. Their impact on new model "
            "answers is unmeasured.",
            "",
            "The shorter protocol reduces wire and visible context. In this paired trial the ordinary nearby response "
            "produced the most supported answers. The ingestion and storage savings above come from eliminating unused "
            "ranking indexes while preserving the source operations.",
            "",
            "[Complete native study](mixed-mcp-native.md) · "
            "[First-completed answer sensitivity](mixed-mcp-first/outcomes.json) · "
            "[Actual source-call replay](mixed-mcp-native/real-server-error-replay.json) · "
            "[Optional line verification](mixed-mcp-native/flexible-source-replay.json)",
            "",
        ]
    )
    return "\n".join(md)
