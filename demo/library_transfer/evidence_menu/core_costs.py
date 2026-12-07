"""Report actual answer and catalogue usage for a completed ranked-range confirmation."""

import argparse
import math
from collections import defaultdict
from statistics import mean

from demo.library_transfer.costs import charge
from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row

from . import core, transfer

LABELS = {
    transfer.NOTE: "Description-ranked original excerpts",
    core.CORE[1]: "Short and long passages at the same per-question cap",
    "flat": "Ordinary passages at 900",
    "nearby": "Ordinary passages with nearby text at 900",
    "structure": "Deterministic structure at 900",
    "raw425_neighbor": "425-token passages with a full neighbor at 900",
    "raw_multiscale": "Short and long passages at 900",
}
WEIGHTS = [(1, 1), (0.1, 1), (0.1, 5)]


def usage_only(panel):
    """Validate final provider costs without waiting for the independent reviewers."""
    candidates = {}
    originals = {}
    hashes = {}
    out = study.root_for("menu-core-" + panel)
    for stage, arms in (
        (out.name, core.CORE),
        (panel + "-base", ["flat", "nearby", "structure", "raw425_neighbor"]),
        ("raw-" + panel, ["raw_multiscale"]),
    ):
        loc = study.root_for(stage)
        path = loc / "answers.json"
        if not path.exists():
            if stage == out.name:
                raise FileNotFoundError(path)
            continue
        _, packets = study.verify_seal(loc)
        hashes[stage] = study.filehash(path)
        for arm in arms:
            group = {}
            token_counts = []
            for row in study.read(path):
                if row["arm"] != arm:
                    continue
                q = packets[row["id"]]
                prompt = study.native.prompt(q["question"], q[arm]["text"])
                source = study.root_for(row.get("reusedFrom") or stage)
                receipt = study.read(source / "sessions" / row["receipt"] / "receipt.json")
                assert row["promptSHA256"] == study.qc.digest(prompt.encode()) == receipt["inputSHA256"]
                assert row["thread"] == receipt["thread"] and row["usage"] == receipt["usage"]
                key = row["tier"], row["id"]
                assert key not in group
                group[key] = row["usage"]
                token_counts.append(q[arm]["tokens"])
            assert len(group) == len(packets) * len(study.native.MODELS)
            candidates[arm] = group
            originals[arm] = round(mean(token_counts), 1)
    compiled = study.root_for(panel + "-catalogue-ingest") / "usage.json"
    usage = [r["usage"] for r in study.read(compiled)]
    estimates = {}
    equal_prefix = {}
    for arm, group in candidates.items():
        if arm == transfer.NOTE:
            continue
        assert group.keys() == candidates[transfer.NOTE].keys()
        for tier in study.native.MODELS:
            pairs = [(base, candidates[transfer.NOTE][k]) for k, base in group.items() if k[0] == tier]
            estimates[f"{tier}/{arm}"] = break_even(usage, pairs)
            normalized = []
            for base, candidate in pairs:
                common = min(base["cached_input_tokens"], candidate["cached_input_tokens"])
                normalized.append(
                    ({**base, "cached_input_tokens": common}, {**candidate, "cached_input_tokens": common})
                )
            equal_prefix[f"{tier}/{arm}"] = break_even(usage, normalized)
    data = {
        "panel": panel,
        "scope": "Verified provider usage and complete inputs only; answer quality is graded separately.",
        "answerFileSHA256": hashes,
        "compiledUsageSHA256": study.filehash(compiled),
        "meanRenderedSourceTokens": originals,
        "breakEven": estimates,
    }
    study.write_once(out / f"provider-costs-{len(candidates)}-arms.json", data)
    study.write_once(
        out / f"common-cache-prefix-{len(candidates)}-arms.json",
        {
            "panel": panel,
            "verifiedInputs": hashes,
            "scope": "Counterfactual sensitivity. Within each "
            "question/model pair, give both answering arms the same cached-prefix token count while preserving "
            "their actual total input and output. Installation retains its actual cache usage. Shared service "
            "prefix caching can dominate delivery-dependent cost on individual native runs.",
            "breakEven": equal_prefix,
        },
    )
    return data


def break_even(usage, pairs):
    results = []
    for cache, output in WEIGHTS:
        install = sum(charge(u, cache, output) for u in usage)
        savings = mean(charge(b, cache, output) - charge(c, cache, output) for b, c in pairs)
        results.append(
            {
                "cacheWeight": cache,
                "outputWeight": output,
                "installation": round(install, 1),
                "savedPerQuery": round(savings, 1),
                "breakEvenQueries": math.ceil(install / savings) if savings > 0 else None,
            }
        )
    return results


def report(panel):
    out = study.root_for("menu-core-" + panel)
    usage_data = usage_only(panel)
    common_file = f"common-cache-prefix-{len(usage_data['meanRenderedSourceTokens'])}-arms.json"
    core.report(panel)
    reports = sorted(out.glob("supported-*-arms.json"), key=lambda p: int(p.name.split("-")[1]))
    quality = study.read(reports[-1])
    arms = list(quality["paired"])
    compiled = study.root_for(panel + "-catalogue-ingest")
    usage = [r["usage"] for r in study.read(compiled / "usage.json")]
    samples = defaultdict(dict)
    for name, digest in quality["includedReviewFiles"].items():
        origin = study.root_for(name)
        assert digest == study.filehash(origin / "reviews.json")
        for r in study.read(origin / "answers.json"):
            arm = r["arm"]
            if arm in [transfer.NOTE, *arms] and (r["tier"], r["id"]) not in samples[arm]:
                samples[arm][r["tier"], r["id"]] = r["usage"]
    estimates = {}
    for arm in arms:
        assert samples[arm].keys() == samples[transfer.NOTE].keys()
        for tier in study.native.MODELS:
            pairs = [(base, samples[transfer.NOTE][k]) for k, base in samples[arm].items() if k[0] == tier]
            assert len(pairs) == quality["entirePanel"]
            estimates[f"{tier}/{arm}"] = break_even(usage, pairs)
    totals = {k: sum(u[k] for u in usage) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
    data = {
        "panel": panel,
        "qualityReportSHA256": study.filehash(reports[-1]),
        "compilerReceiptSHA256": study.filehash(compiled / "usage.json"),
        "compiledWith": study.native.MODELS["sol"],
        "compilerUsage": totals,
        "compilerCalls": len(usage),
        "compilerWallSeconds": study.read(compiled / "wall.json")["elapsedSeconds"],
        "breakEven": estimates,
    }
    tag = reports[-1].stem.removeprefix("supported-")
    study.write_once(out / f"usage-{tag}.json", data)
    q = quality["entirePanel"]
    body = [
        f"# Description-ranked search on {panel.upper()}",
        "",
        f"All {q} standalone, whole-library questions were answered independently by each model. "
        "Each arm used one search and one answer turn. Two blind reviewers graded the original citations, "
        "with a third review for disagreements. The description was used only for indexing.",
        "",
        table_row(
            [
                "Evidence returned",
                "Luna correct / fully supported",
                "Sol correct / fully supported",
                "Mean source tokens",
                "Median answer seconds, Luna / Sol",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:"]),
    ]
    for arm in [transfer.NOTE, *arms]:
        luna, sol = [quality["metrics"][f"{t}/{arm}"] for t in ("luna", "sol")]
        body.append(
            table_row(
                [
                    LABELS[arm],
                    f"{luna['correct']} / {luna['fullySupported']}",
                    f"{sol['correct']} / {sol['fullySupported']}",
                    luna["meanSourceTokens"],
                    f"{luna['medianNativeSeconds']} / {sol['medianNativeSeconds']}",
                ]
            )
        )
    body.extend(
        [
            "",
            "The following comparisons count a win when only the description-ranked reader gave "
            "a fully supported answer. Intervals resample whole questions within source family and "
            "preserve the pairing between models.",
            "",
            table_row(
                ["Comparison", "Wins / losses", "Difference in percentage points", "Paired 95% interval in points"]
            ),
            table_row(["---", "---:", "---:", "---:"]),
        ]
    )
    for arm, m in quality["paired"].items():
        low, high = m["pairedClusterBootstrap95PP"]
        body.append(table_row([LABELS[arm], f"{m['wins']} / {m['losses']}", m["gainPP"], f"{low} to {high}"]))
    body.extend(
        [
            "",
            "## Cost to install and serve",
            "",
            f"Creating this catalogue took {len(usage)} Sol calls, {totals['input_tokens']:,} input tokens "
            f"including {totals['cached_input_tokens']:,} cached, and {totals['output_tokens']:,} output tokens. "
            f"It took {data['compilerWallSeconds'] / 60:.1f} minutes on four native workers. "
            "The estimates below use the actual full provider usage on each paired answer. Positive savings "
            "repay catalogue installation after the stated number of queries to an unchanged library. "
            "The estimates assume a common per-unit rate for the ingestion and answering model. "
            "For a compiler three times as expensive per weighted token, multiply the break-even query count by three.",
            "",
            table_row(
                [
                    "Model and comparison",
                    "Gross tokens saved per answer",
                    "Gross break-even queries",
                    "Weighted tokens saved per answer",
                    "Weighted break-even queries",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:"]),
        ]
    )
    for key, values in estimates.items():
        tier, arm = key.split("/")
        gross, _, weighted = values

        def payback(v):
            count = v["breakEvenQueries"]
            return "No payback" if count is None else f"{count:,}"

        body.append(
            table_row(
                [
                    f"{tier.title()} · {LABELS[arm]}",
                    gross["savedPerQuery"],
                    payback(gross),
                    weighted["savedPerQuery"],
                    payback(weighted),
                ]
            )
        )
    body.extend(
        [
            "",
            "Gross accounting weights every input and output token equally. Weighted accounting assigns "
            "one unit to an uncached input token, 0.1 to a cached input token, and five to an output token. "
            "These are sensitivity assumptions. Prompt cache reuse and shared-host timings can vary between "
            "runs. Retrieval-only timings, footprint and source-only counts are in the separate transfer report.",
            "",
            f"[Verified native outcome file]({out.name}/{reports[-1].name}) · "
            f"[Usage by model and cache assumption]({out.name}/usage-{tag}.json) · "
            f"[Equal cached-prefix sensitivity]({out.name}/{common_file}) · "
            "[Original-source transfer and local search costs](ingestion-description-transfer.md)",
            "",
        ]
    )
    target = study.RECORDS / f"ingestion-ranked-answer-confirmation-{panel}-{tag}.md"
    value = "\n".join(body)
    if target.exists():
        assert target.read_text() == value
    else:
        target.write_text(value)
    print(target, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=transfer.PANELS)
    cli.add_argument("--usage-only", action="store_true")
    args = cli.parse_args()
    if args.usage_only:
        usage_only(args.panel)
    else:
        report(args.panel)
