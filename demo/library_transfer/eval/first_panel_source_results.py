"""Join first-panel original-source and note-display confirmations to their ordinary controls."""

import argparse
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.evidence_menu.core_costs import break_even

from . import study
from .raw_report import table_row

NAMES = {
    "flat": "Ordinary passages",
    "nearby": "Passages plus nearby text",
    "raw_multiscale": "Short and long passages",
    "raw425_neighbor": "425-token passages and a full neighbor",
    "sameOriginal": "Matched originals alone",
    "withNote": "Identical originals and generated reading note",
    "bundle760": "Source bundle, 760-token ceiling",
    "bundle900": "Source bundle, 900-token ceiling",
}


def report(stage):
    note = stage == "reading-note-u1"
    panel = "u2" if stage == "u2-bundle" else "u1"
    out = study.root_for(stage)
    chosen = ["sameOriginal", "withNote"] if note else ["bundle760", "bundle900"]
    reference = ["flat", "nearby", "raw425_neighbor", "raw_multiscale"]
    groups = [
        (out, chosen),
        (study.root_for(panel + "-base"), reference[:3]),
        (study.root_for("raw-" + panel), reference[3:]),
    ]
    data = defaultdict(dict)
    checks = {}
    for grp, arms in groups:
        _, vg = study.verify_seal(grp)
        reviewed = study.read(grp / "reviews.json")
        answers = study.read(grp / "answers.json")
        checks[grp.name] = study.filehash(grp / "reviews.json")
        assert reviewed["answersSHA256"] == study.filehash(grp / "answers.json")
        joined = {(a["id"], a["tier"], a["arm"]): a for a in answers}
        for r in reviewed["rows"]:
            a, q, t = r["arm"], r["id"], r["tier"]
            if a in arms:
                actual = joined[q, t, a]
                view = vg[q][a]
                if a == "withNote":
                    assert view["sources"] == vg[q]["sameOriginal"]["sources"]
                data[t, q][a] = {
                    **r,
                    **actual,
                    "genre": vg[q]["genre"],
                    "renderedTokens": view["tokens"],
                    "originalPacketTokens": vg[q]["sameOriginal"]["tokens"] if a == "withNote" else view["tokens"],
                }
    assert all(set(row) == set(chosen + reference) for row in data.values())
    queries = {q: q for _, q in data}
    matched = {r["id"] for r in study.read(out / "matches.json") if r["match"] is not None} if note else set(queries)
    for t in study.native.MODELS:
        assert {q for tier, q in data if t == tier} == set(queries)
    metrics = {}
    comparisons = {}
    costs = {}
    overhead = [r["usage"] for r in study.read(study.root_for(panel + "-catalogue-ingest") / "usage.json")]
    gross = sum(u["input_tokens"] + u["output_tokens"] for u in overhead)
    target = "withNote" if note else "bundle900"
    for scope in ["all", "activated"] if note else ["all"]:
        subset = {k: v for k, v in data.items() if scope == "all" or k[1] in matched}
        for a in chosen + reference:
            for tier in study.native.MODELS:
                records = [v[a] for k, v in subset.items() if k[0] == tier]
                metrics[scope + "/" + tier + "/" + a] = {
                    "n": len(records),
                    "correct": sum(r["correct"] for r in records),
                    "supported": sum(r["supported"] for r in records),
                    "meanRenderedTokens": round(mean(r["renderedTokens"] for r in records), 1),
                    "meanOriginalPacketTokens": round(mean(r["originalPacketTokens"] for r in records), 1),
                    "meanGrossProviderTokens": round(
                        mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in records), 1
                    ),
                    "medianAnswerSeconds": round(median(r["elapsedMs"] for r in records) / 1000, 2),
                }
        for arm, bases in (
            [(target, ["sameOriginal", *reference]), ("sameOriginal", ["flat"])]
            if note
            else [(a, reference) for a in chosen]
        ):
            for base in bases:
                comparisons[f"{scope}/{arm}/{base}"] = analysis.paired(subset, base, arm, queries)
                if scope == "all" and base in reference:
                    for tier in study.native.MODELS:
                        pairs = [(row[base]["usage"], row[arm]["usage"]) for (t, _), row in subset.items() if t == tier]
                        costs[f"{tier}/{arm}/{base}"] = break_even(overhead, pairs)
    summary = {
        "stage": stage,
        "questions": len(queries),
        "noteActivated": len(matched) if note else None,
        "reviewSHA256": checks,
        "metrics": metrics,
        "paired": comparisons,
        "weightedBreakEven": costs,
    }
    artifacts = out / "standalone-comparison.json"
    study.write_once(artifacts, summary)
    body = [
        "# "
        + (
            "Does the agent benefit from seeing an ingestion note?"
            if note
            else "Do grouped sources improve standalone answers?"
        ),
        "",
        f"Both models answered all {len(queries)} questions against the same {panel.upper()} library. "
        + (
            f"A source-bound note was available on {len(matched)}. The two arms show identical original passages. "
            "One also shows a generated reading note. Blind judges checked the original text and citations."
            if note
            else "The service returned source ranges grouped at ingestion under a budget of 760 or 900 tokens. "
            "The unchanged passage controls ran on the same files and questions."
        ),
        "",
    ]
    for scope in ["all", "activated"] if note else ["all"]:
        body.extend(
            [
                "## "
                + (f"All {len(queries)} questions" if scope == "all" else "Questions with a qualifying reading note"),
                "",
                table_row(
                    [
                        "Reader",
                        "Luna correct / supported",
                        "Sol correct / supported",
                        "Mean rendered tokens",
                        "Mean original packet tokens",
                        "Median Luna / Sol answer seconds",
                    ]
                ),
                table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
            ]
        )
        for arm in chosen + reference:
            a, b = [metrics[f"{scope}/{t}/{arm}"] for t in ("luna", "sol")]
            body.append(
                table_row(
                    [
                        NAMES[arm],
                        f"{a['correct']} / {a['supported']}",
                        f"{b['correct']} / {b['supported']}",
                        a["meanRenderedTokens"],
                        a["meanOriginalPacketTokens"],
                        f"{a['medianAnswerSeconds']} / {b['medianAnswerSeconds']}",
                    ]
                )
            )
        body.append("")
    body.extend(
        [
            "## Paired differences in fully supported answers",
            "",
            table_row(
                ["Questions", "Reader", "Comparison", "Wins / losses", "Change in points", "Paired 95% interval"]
            ),
            table_row(["---", "---", "---", "---:", "---:", "---:"]),
        ]
    )
    for key, r in comparisons.items():
        scope, a, b = key.split("/")
        lo, hi = r["pairedClusterBootstrap95PP"]
        body.append(
            table_row([scope, NAMES[a], NAMES[b], f"{r['wins']} / {r['losses']}", r["gainPP"], f"{lo} to {hi}"])
        )
    body.extend(
        [
            "",
            "Trials used one answer call. Measured native times include provider scheduling and the shared host. "
            f"The catalogue cost {len(overhead)} Sol calls and {gross:,} "
            "gross provider tokens to create. The comparison file "
            "records break-even query counts at three cache and output price assumptions.",
            "",
            f"[Paired results, token costs and receipt hashes]({stage}/standalone-comparison.json) · "
            f"[Blind review decisions]({stage}/reviews.json)",
            "",
        ]
    )
    path = study.RECORDS / f"{stage}-supported-answers.md"
    text = "\n".join(body)
    if path.exists():
        assert text == path.read_text()
    else:
        path.write_text(text)
    print(path, flush=True)
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("u1-bundle", "u2-bundle", "reading-note-u1"))
    report(cli.parse_args().stage)
