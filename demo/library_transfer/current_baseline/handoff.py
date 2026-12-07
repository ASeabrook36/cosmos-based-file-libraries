"""One reproducible handoff for the independent standalone setting comparison."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.geometry.join import verify_stage
from demo.library_transfer.geometry.report import table

from .format_coverage import adjusted
from .native_pairs import analyze
from .sizes import OUT


def run():
    labels = {
        "current425Near": "Actual 425/50 + neighbor",
        "current500Near": "Actual 500/50 + neighbor",
        "flat": "Ordinary 190",
        "nearby": "Ordinary 190 + nearby text",
        "raw425_neighbor": "Ordinary 425 + neighbor",
    }
    source = defaultdict(list)
    answers = defaultdict(list)
    pending = []
    for sample in ("u1", "u2"):
        prod = "current-size-" + sample
        ordinary = sample + "-base"
        _, live = verify_stage(prod)
        assert live
        _, base = verify_stage(ordinary)
        if not base:
            pending.append(sample.upper())
        _, qprod = study.verify_seal(study.root_for(prod))
        _, qbase = study.verify_seal(study.root_for(ordinary))
        assert qprod.keys() == qbase.keys()
        evaluator = adjusted(ProofCoverage(sample.upper()))
        for name in labels:
            x = live if name.startswith("current") else base
            packets = qprod if name.startswith("current") else qbase
            for uid, q in packets.items():
                source[name].append(evaluator.score(uid, q[name]))
                if x:
                    for tier in ("luna", "sol"):
                        a = x["answers"][tier, uid, name]
                        g = x["grades"][tier, uid, name]
                        answers[name, tier].append(
                            (
                                g["supported"],
                                a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                                a["elapsedMs"] / 1000,
                                q[name]["tokens"],
                            )
                        )
    counts = []
    for k, v in labels.items():
        s = [a for a in source[k] if a is not None]
        cells = [v, f"{sum(s)}/{len(s)}"]
        for t in ("luna", "sol"):
            g = answers[k, t]
            cells.append(f"{sum(a[0] for a in g)}/{len(g)}" + (" (U1 only)" if len(g) == 29 else ""))
        counts.append(cells)
    pairs = analyze()
    md = [
        "# Changing the existing file-library chunk size",
        "The local production parser and chunker were run at targets of 500 and 425 tokens with the same overlap of "
        "50. Both indexes kept the source headings and the better-scoring adjacent chunk. Every question had the "
        "same 900-token evidence allowance. Two independent public samples supplied 64 human-written standalone "
        "questions in total, over 72 and 71 files. One question lacks a complete exact text source label. All 64 "
        "remain in the independently graded answer metric.",
        table(["Reader", "Complete source / 63", "Smaller model supported", "Stronger model supported"], counts),
        "## Paired production result",
        table(
            [
                "Panel",
                "Tier",
                "425 vs 500",
                "Gains / losses",
                "Net pp [95% source-cluster]",
                "Mean full token delta",
                "Median paired answer seconds delta",
            ],
            [
                [
                    r["panel"],
                    r["tier"],
                    f"{r['after']} vs {r['before']} / {r['n']}",
                    f"{r['gains']} / {r['losses']}",
                    f"{r['differencePP']} {r['clusterInterval']}",
                    r["meanTokenChange"],
                    r["medianElapsedChangeSeconds"],
                ]
                for r in pairs["rows"]
                if r["comparator"] == "current500Near" and r["inclusion"] == "all"
            ],
        ),
        "The smaller model improved more, particularly on the first sample. The stronger-model interval includes "
        "both a benefit and a loss. Both 425 and 500 copied source headings into the searchable text, so this "
        "comparison on its own cannot establish the benefit of heading metadata. Five questions had identical "
        "visible prompts at the two settings. Evaluators independently judged each answer against the evidence "
        "the model could actually see.",
        "## Comparison with earlier ordinary readers",
        table(
            ["Ordinary control", "Tier", "425 vs ordinary / 64", "Gains / losses", "Net pp [95% source-cluster]"],
            [
                [
                    labels[r["comparator"]],
                    r["tier"],
                    f"{r['after']} vs {r['before']} / {r['n']}",
                    f"{r['gains']} / {r['losses']}",
                    f"{r['differencePP']} {r['clusterInterval']}",
                ]
                for r in pairs["rows"]
                if r["panel"] == "standalone U1+U2" and r["comparator"] != "current500Near"
                and r["inclusion"] == "all"
            ],
        ),
        "## Serving cost",
        table(
            [
                "Reader",
                "Tier",
                "Cases",
                "Mean evidence tokens",
                "Mean system + evidence + answer tokens",
                "Median answer seconds",
            ],
            [
                [
                    labels[a],
                    t,
                    len(z),
                    round(mean(v[3] for v in z), 2),
                    round(mean(v[1] for v in z), 1),
                    round(median(v[2] for v in z), 2),
                ]
                for (a, t), z in answers.items()
            ],
        ),
        "Answer tokens include the entire native model input, cached input and output. The three ordinary arms "
        "were served from an earlier schedule, so their times include different background conditions. "
        "In a separate local replay the existing 500 and 425 settings took median 9.07 and 9.97 milliseconds "
        "per warmed query. Local index storage changed from 20,134,423 to 20,258,203 bytes across these six test "
        "libraries. This work used included Codex sessions and the local CPU encoder.",
        "[Individual paired results](native-pairs.md) · [Full native cost](full-native-cost.md) · "
        "[Index timing and size](physical-readout.md) · [Evidence budget](crossover/readout.md) · "
        "[Carried headings](headings/readout.md) · [Internal headings and repeated titles](headings/title-factor/readout.md)",
    ]
    if pending:
        md.insert(
            3,
            "Ordinary counts cover the completed first sample. Pending full "
            "grades for " + ", ".join(pending) + ".",
        )
    (OUT / "standalone-handoff.md").write_text("\n\n".join(md) + "\n")
    print(counts, pending)


if __name__ == "__main__":
    run()
