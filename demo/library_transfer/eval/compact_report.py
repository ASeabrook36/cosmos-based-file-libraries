"""Write the compact reader's human-readable transfer and timing results from verified native receipts."""

import argparse

from . import study


def diff(v):
    return f"{v:+.1f}"


def report(include_timing):
    panels = {"primary": "Unscoped mixed library", "external-a": "Published named-file library"}
    arms = {
        "flat": "Passages",
        "nearby": "Passages with neighbors",
        "structure": "Full structure",
        "compact": "Ten source units",
    }
    texts = [
        "# Compact evidence transfer",
        "",
        "The compact reader takes up to ten independently located units from the structural ranking. "
        "It brings the original column headers or section labels and groups excerpts in source order "
        "under their original filenames. "
        "Each model answered using only one search packet. Two independent blind reviews graded each "
        "distinct case, with a third deciding disagreements.",
        "",
    ]
    for panel, title in panels.items():
        base = study.root_for("compact-" + panel)
        d = study.read(base / "compact-comparison.json")
        m = d["answers"]["metrics"]
        corpus = d["corpus"]
        texts.extend(
            [
                f"## {title}",
                "",
                f"{corpus['documents']} source documents, {corpus['whitespaceDelimitedWords']:,} words, "
                f"{corpus['flatPassages']} passage windows and {corpus['structuralUnits']} authored units. "
                f"Both models answered {d['questions']} questions across six source families. "
                f"Auditing the rendered output matched all {d['verifiedAtomicSourceSlices']:,} atomic slices "
                f"to their original document under {d['verifiedCompactSourceAnchors']:,} visible location labels.",
                "",
                "| Reader | Evidence tokens per question | Luna fully supported | Sol fully supported "
                "| Luna provider tokens | Sol provider tokens |",
                "| --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for a, label in arms.items():
            lu = m[a + "-luna"]
            so = m[a + "-sol"]
            texts.append(
                f"| {label} | {lu['meanEvidenceTokens']:.0f} | {lu['fullySupported']}/{lu['n']} | "
                f"{so['fullySupported']}/{so['n']} | {lu['meanProviderTotalTokens']:,.0f} | "
                f"{so['meanProviderTotalTokens']:,.0f} |"
            )
        texts.extend(
            [
                "",
                "The following controls received a separate cap for each question, equal to the "
                "compact reader’s actual source-token count for that question. All token means "
                "include source labels.",
                "",
                "| Matched control | Mean evidence tokens | Luna fully supported | Sol fully "
                "supported | Paired change with compact, pp | 95% cluster interval, pp |",
                "| --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for a, label in list(arms.items())[:3]:
            fixed = a + "_matched"
            lu = m[fixed + "-luna"]
            so = m[fixed + "-sol"]
            pair = d["answers"]["paired"]["compact vs " + fixed]
            lo, hi = pair["pairedClusterBootstrap95PP"]
            texts.append(
                f"| {label} | {lu['meanEvidenceTokens']:.0f} | {lu['fullySupported']}/{lu['n']} | "
                f"{so['fullySupported']}/{so['n']} | {diff(pair['gainPP'])} | {diff(lo)} to {diff(hi)} |"
            )
        texts.extend(
            [
                "",
                "Full-budget comparisons, both tiers combined",
                "",
                "| Comparator | Compact wins | Compact losses | Change, pp | 95% cluster interval, pp |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for a, label in list(arms.items())[:3]:
            pair = d["answers"]["paired"]["compact vs " + a]
            lo, hi = pair["pairedClusterBootstrap95PP"]
            texts.append(
                f"| {label} | {pair['wins']} | {pair['losses']} | {diff(pair['gainPP'])} | {diff(lo)} to {diff(hi)} |"
            )
        texts.extend(
            [
                "",
                "Differences are percentage points in fully supported answers. The intervals resample "
                "questions in the mixed library and source documents in the named-file library within "
                "each family, keeping the two model answers together.",
                "",
            ]
        )
        if panel == "external-a":
            sens = d["independentGovernmentKeySensitivity"]
            mm = sens["metrics"]
            texts.append(
                "An independent source audit flagged seven unsupported government reference answers "
                "and one underspecified government question. "
                "Excluding those eight leaves 40 questions per tier. Compact scored "
                f"{mm['compact-luna']['fullySupported']}/40 on Luna and "
                f"{mm['compact-sol']['fullySupported']}/40 on Sol. "
                f"Flat scored {mm['flat-luna']['fullySupported']}/40 and "
                f"{mm['flat-sol']['fullySupported']}/40 respectively. "
                "The full 48-question result above includes every prespecified question."
            )
            texts.append("")
        decomposition = d["sourceTokenDecomposition"]
        texts.extend(
            [
                f"The full structural packet averaged {decomposition['fullStructuralPacket']:.0f} source tokens. "
                f"Stopping at ten units used {decomposition['tenUnitsWithOriginalLabels']:.0f}. "
                f"Sharing repeated source labels brought that to {decomposition['tenUnitsWithScopedLabels']:.0f}.",
                "",
            ]
        )
        warm = study.read(base / "compact-warm.json")["metrics"]
        texts.append(
            "Median local search time in four serial counterbalanced passes was "
            + ", ".join(f"{warm[a]['p50']:.2f} ms for {label.lower()}" for a, label in arms.items())
            + ". "
            "Every warm search reproduced its sealed source packet exactly."
        )
        texts.extend(
            [
                "",
                "[Paired results, family breakdowns, tokens and blind review "
                f"counts]({base.name}/compact-comparison.json)",
                "",
            ]
        )
    if include_timing:
        timing = study.read(study.root_for("compact-timing") / "outcomes.json")
        texts.extend(
            [
                "## Serial end-to-end timing",
                "",
                "One question was selected by hash from each family in each library. Each tier "
                "answered all twelve questions with each reader in two waves. "
                "The second wave reversed reader order for each question and tier. One model request "
                "was outstanding at a time. "
                "All 144 sessions were new. End-to-end time includes the actual warm local search, "
                "prompt rendering, quota check, dispatch, native completion and receipt archival.",
                "",
                "| Model | Reader | Evidence tokens, mean | Provider tokens, mean | Native seconds, "
                "median | End-to-end seconds, median |",
                "| --- | --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for t in ("luna", "sol"):
            for a in ("flat", "structure", "compact"):
                m = timing["metrics"][t + "/" + a]
                texts.append(
                    f"| {t.title()} | {arms[a]} | {m['evidenceTokens']['mean']:.0f} | "
                    f"{m['providerTotal']['mean']:,.0f} | {m['modelMs']['p50'] / 1000:.2f} | "
                    f"{m['totalMs']['p50'] / 1000:.2f} |"
                )
        texts.extend(
            [
                "",
                "[Paired repeated-question timing intervals and all-overhead metrics](compact-timing/outcomes.json)",
                "",
            ]
        )
    texts.extend(
        [
            "## Interpreting cost",
            "",
            "Evidence tokens count rendered excerpts under cl100k_base. Provider tokens sum actual "
            "metered input and output, including the model’s standard Codex context. Cached input is "
            "a subset of input. "
            "Per-tier provider token details, physical grading overhead and source-token counts are "
            "available in the linked results. "
            "The quality trials reused identical baseline receipts across waves, so differences in "
            "their wall time also reflect service load. "
            "These are included-quota local prototypes. They provide no measurements of Azure request "
            "units or production dollar costs.",
            "",
        ]
    )
    return "\n".join(texts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--with-timing", action="store_true")
    a = p.parse_args()
    path = study.RECORDS / ("compact-transfer-report.md" if a.with_timing else "compact-accuracy-report.md")
    content = report(a.with_timing)
    if path.exists():
        assert path.read_text() == content
    else:
        path.write_text(content)
    print(path)
