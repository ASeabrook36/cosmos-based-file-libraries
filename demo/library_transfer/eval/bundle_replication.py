"""Join both independently sealed native bundle trials by original source, including installation."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.evidence_menu.core_costs import break_even

from . import source_clustered, study
from .first_panel_source_results import NAMES
from .raw_report import table_row


def compare():
    arms = ["bundle760", "bundle900", *source_clustered.FULL]
    data = defaultdict(dict)
    clusters, overhead, panels, hashes = {}, [], {}, {}
    for panel in ("u1", "u2"):
        bundle = study.root_for(panel + "-bundle")
        totals = study.read(bundle / "original-source-clustered.json")
        compiled = study.read(bundle / "standalone-comparison.json")
        assert totals["reviews"] == compiled["reviewSHA256"]
        design, selected = study.verify_seal(bundle)
        fixture = study.ROOT / design["fixture"]
        by_id = {r["id"]: r["sourceDocument"] for r in study.read(fixture / "candidates.json")}
        sources = {q: by_id[q] for q in selected}
        assert not sources.keys() & clusters.keys() and not set(sources.values()) & set(clusters.values())
        clusters.update(sources)
        install = [r["usage"] for r in study.read(study.root_for(panel + "-catalogue-ingest") / "usage.json")]
        overhead.extend(install)
        panels[panel] = {
            "questions": len(selected),
            "sourceFiles": len(set(sources.values())),
            "indexedFiles": len(study.read(fixture / "provenance.json")["files"]),
            "installationCalls": len(install),
            "installationGrossTokens": sum(u["input_tokens"] + u["output_tokens"] for u in install),
            "supportedByTier": {a: totals["arms"][a]["tierSupported"] for a in arms},
        }
        timings = {}
        for f in ("-paired-bundle.json", "-raw.json"):
            for r in study.read(study.RECORDS / (panel + f)):
                for a, view in r["arms"].items():
                    timings[r["id"], a] = view
        for loc, names in (
            (bundle, arms[:2]),
            (study.root_for(panel + "-base"), source_clustered.FULL[:3]),
            (study.root_for("raw-" + panel), ["raw_multiscale"]),
        ):
            _, views = study.verify_seal(loc)
            hashes[loc.name] = study.filehash(loc / "reviews.json")
            assert totals["reviews"][loc.name] == hashes[loc.name]
            assignments = {(r["tier"], r["id"], r["arm"]): r for r in study.read(loc / "answers.json")}
            for d in study.read(loc / "reviews.json")["rows"]:
                t, q, a = d["tier"], d["id"], d["arm"]
                if a not in names:
                    continue
                view = views[q][a]
                lookup = timings[q, a]
                assert view["text"] == lookup["text"]
                actual = assignments[t, q, a]
                data[t, q][a] = {
                    **d,
                    "genre": views[q]["genre"],
                    "tokens": view["tokens"],
                    "lookupMs": lookup["retrievalMs"],
                    "elapsedMs": actual["elapsedMs"],
                    "usage": actual["usage"],
                }
    assert len(data) == len(clusters) * len(study.native.MODELS)
    assert all(set(v) == set(arms) for v in data.values())
    comparisons = {a + "/" + b: analysis.paired(data, b, a, clusters) for a in arms[:2] for b in source_clustered.FULL}
    metrics, costs = {}, {}
    for a in arms:
        for tier in study.native.MODELS:
            values = [v[a] for (t, _), v in data.items() if t == tier]
            metrics[tier + "/" + a] = {
                "supported": sum(v["supported"] for v in values),
                "correct": sum(v["correct"] for v in values),
                "meanRendered": round(mean(v["tokens"] for v in values), 1),
                "medianRetrievalMs": round(median(v["lookupMs"] for v in values), 1),
                "medianTotalSeconds": round(median((v["lookupMs"] + v["elapsedMs"]) / 1000 for v in values), 2),
                "meanInput": round(mean(v["usage"]["input_tokens"] for v in values), 1),
                "meanCached": round(mean(v["usage"]["cached_input_tokens"] for v in values), 1),
                "meanOutput": round(mean(v["usage"]["output_tokens"] for v in values), 1),
            }
            if a in arms[:2]:
                for b in source_clustered.FULL:
                    pairs = [(v[b]["usage"], v[a]["usage"]) for (t, _), v in data.items() if t == tier]
                    normalized = []
                    for prior, current in pairs:
                        common = min(prior["cached_input_tokens"], current["cached_input_tokens"])
                        normalized.append(
                            ({**prior, "cached_input_tokens": common}, {**current, "cached_input_tokens": common})
                        )
                    costs[tier + "/" + a + "/" + b] = {
                        "observed": break_even(overhead, pairs),
                        "equalCachePrefix": break_even(overhead, normalized),
                    }
    result = {
        "protocol": "U1 nominated the 760-token bundle through the registered efficiency gate. "
        "U2 was graded independently. The combined comparison is descriptive. Paired uncertainty "
        "keeps both model responses together and resamples original source files within genre.",
        "reviewSHA256": hashes,
        "panels": panels,
        "questions": len(clusters),
        "originalQuestionFiles": len(set(clusters.values())),
        "metrics": metrics,
        "comparisons": comparisons,
        "weightedBreakEven": costs,
    }
    study.write_once(study.RECORDS / "bundle-independent-replication.json", result)
    return result


def render(result):
    panels, stats = result["panels"], result["metrics"]
    lines = [
        "# Selecting groups of original passages before people search",
        "",
        "At ingestion, a language model wrote short search descriptions and identified one or more related "
        "line ranges in each file. During search the service ranked those descriptions along with lexical "
        "and dense passage matches, then delivered the original lines with their citations. The answer model "
        "got a single evidence packet. This test compared the 760- and 900-token packets with four "
        "unchanged passage strategies capped at 900.",
        "",
        f"The first and second libraries contained {panels['u1']['indexedFiles']} and "
        f"{panels['u2']['indexedFiles']} indexed files. The {result['questions']} standalone questions drew "
        f"on {result['originalQuestionFiles']} distinct original files. Each search ran across its entire "
        "library. Each model answered every question, and blinded review required factual correctness and "
        "visible source support for the answer.",
        "",
        table_row(
            [
                "Reader",
                "First library Luna / Sol · 29 each",
                "Independent library Luna / Sol · 35 each",
                "Mean source tokens",
                "Median lookup ms",
                "Median end-to-end seconds Luna / Sol",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for a in ["bundle760", "bundle900", *source_clustered.FULL]:
        pair = {p: " / ".join(str(x["supportedByTier"][a][t]) for t in ("luna", "sol")) for p, x in panels.items()}
        x, y = [stats[t + "/" + a] for t in ("luna", "sol")]
        lines.append(
            table_row(
                [
                    NAMES[a],
                    pair["u1"],
                    pair["u2"],
                    x["meanRendered"],
                    x["medianRetrievalMs"],
                    f"{x['medianTotalSeconds']} / {y['medianTotalSeconds']}",
                ]
            )
        )
    lines.extend(
        [
            "",
            "## Paired outcomes over both libraries",
            "",
            table_row(
                [
                    "Candidate",
                    "Ordinary control",
                    "Wins / losses",
                    "Change in points",
                    "95% interval across original files",
                ]
            ),
            table_row(["---", "---", "---:", "---:", "---:"]),
        ]
    )
    for k, v in result["comparisons"].items():
        a, b = k.split("/")
        lo, hi = v["pairedClusterBootstrap95PP"]
        lines.append(
            table_row(
                [NAMES[a], NAMES[b], f"{v['wins']} / {v['losses']}", f"{v['gainPP']:+.2f}", f"{lo:+.2f} to {hi:+.2f}"]
            )
        )
    lines.extend(
        [
            "",
            "## What it costs",
            "",
            f"Building both catalogues took {sum(x['installationCalls'] for x in panels.values())} included Sol "
            f"calls and {sum(x['installationGrossTokens'] for x in panels.values()):,} gross provider tokens. "
            "Both answer models used the same catalogue. The break-even calculation charges the full installation "
            "and uses the actual observed query mix. A blank payback means the candidate had no positive "
            "per-query savings at those token weights.",
            "",
            table_row(
                [
                    "760-token bundle compared with",
                    "Luna / Sol payback at equal token weights",
                    "Luna / Sol payback at 0.1× cached input and 5× output",
                ]
            ),
            table_row(["---", "---:", "---:"]),
        ]
    )
    for b in source_clustered.FULL:
        values = [result["weightedBreakEven"][f"{t}/bundle760/{b}"]["observed"] for t in ("luna", "sol")]

        def display(i, rows):
            return " / ".join(f"{a[i]['breakEvenQueries']:,}" if a[i]["breakEvenQueries"] else "—" for a in rows)

        lines.append(table_row([NAMES[b], display(0, values), display(2, values)]))
    lines.extend(
        [
            "",
            "Actual runtime includes native CLI startup and model scheduling under shared host load. "
            "Catalogue cost and the range of timing across runs matter separately from the reduction in "
            "visible source tokens. These are included-quota measurements, with no Azure expenditure.",
            "",
            "[Question-paired results and provider usage](bundle-independent-replication.json) · "
            "[First-library gate](bundle-u2-native-decision.json) · "
            "[Independent replication](u2-bundle/original-source-clustered.json)",
            "",
        ]
    )
    dest = study.RECORDS / "bundle-independent-replication.md"
    value = "\n".join(lines)
    if dest.exists():
        assert value == dest.read_text()
    else:
        dest.write_text(value)
    print(dest, flush=True)


if __name__ == "__main__":
    render(compare())
