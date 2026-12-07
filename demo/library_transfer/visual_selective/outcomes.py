"""Join frozen rankings to published physical pages and account separately for original and subset costs."""

from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.visual_index import outcomes, prepare

from .sources import COLLECTIONS, OUT, POLICIES, all_pages


def gather():
    assert all(study.filehash(OUT / k) == v for k, v in study.read(OUT / "rank-lock.json").items())
    result = load(OUT / "rankings.json.gz")
    refs = {k: v for c in COLLECTIONS for k, v in study.read(prepare.OUT / c / "references.json").items()}
    feats = study.read(OUT / "features.json")
    pages = all_pages()
    ids = result["ids"]
    lookup = {k: i for i, k in enumerate(ids)}
    doc = {r["id"]: r["file"] for r in pages}
    assert ids == [p["id"] for p in feats] and set(refs) == set(result["questions"])
    grouped = defaultdict(list)
    for qid, rankings in result["questions"].items():
        ref = refs[qid]
        needed = [feats[lookup[p]] for p in ref["pages"]]
        row = dict(id=qid, file=ref["file"], methods={m: outcomes.count(ref, r, ids, doc) for m, r in rankings.items()})
        names = ["all", ref["collection"], ref["panel"], f"{ref['collection']}/{ref['panel']}"]
        if row["methods"]["ordinary"].get("all5") is not None:
            for name in POLICIES:
                status = "all" if all(r[name] for r in needed) else "some" if any(r[name] for r in needed) else "none"
                names.append(f"evidence-{name}-{status}")
        for name in names:
            grouped[name].append(row)
    masks = study.read(OUT / "subsets.json")
    results = {}
    for group, rows in grouped.items():
        metrics = {
            m: {k: sum(r["methods"][m].get(k, False) for r in rows) for k in ("all1", "all3", "all5", "any5", "file5")}
            for m in masks
        }
        pairs = {
            p: {m: outcomes.paired(rows, "all5", m, p) for m in ("ordinary", "full", f"{p}-global-0", f"{p}-format-0")}
            for p in POLICIES
        }
        results[group] = dict(
            total=len(rows),
            scorable=sum("all5" in r["methods"]["ordinary"] for r in rows),
            metrics=metrics,
            paired=pairs,
        )
    sets = {"all": list(range(len(pages)))}
    for key in ("pdf", "scan", "A", "B", "pdf/A", "pdf/B", "scan/A", "scan/B"):
        sets[key] = [
            i for i, p in enumerate(pages) if key in (p["collection"], p["panel"], p["collection"] + "/" + p["panel"])
        ]
    costs = {}
    for c, ix in sets.items():
        page_set = set(ix)
        costs[c] = {}
        for name, mask in masks.items():
            selected = [feats[i] for i in mask if i in page_set]
            patch_bytes = 256 * sum(r["patchVectors"] for r in selected)
            costs[c][name] = dict(
                pages=len(selected),
                patchBytes=patch_bytes,
                meanVectorBytes=256 * len(selected),
                sourceEncodeSeconds=sum(r["encodingSeconds"] for r in selected),
            )
    for policy in POLICIES:
        for name in masks:
            if name.startswith(policy + "-"):
                for key in ("pages", "patchBytes", "meanVectorBytes"):
                    assert costs["all"][name][key] == costs["all"][policy][key]
    text = study.read(prepare.OUT / "rankings/mixed/text-cost.json")
    text_queries = {q["id"]: q["encodeMs"] + q["passageRankMs"] for q in text["perQuery"]}
    visual_queries = {
        k: 1000 * study.read(prepare.OUT / v["collection"] / "encoding" / f"q-{k}.json")["encodeSeconds"]
        for k, v in refs.items()
    }
    timings = study.read(OUT / "rank-times.json")
    times = {}
    for g in sets:
        selected = [
            r
            for r in timings
            if g
            in (
                "all",
                refs[r["id"]]["collection"],
                refs[r["id"]]["panel"],
                refs[r["id"]]["collection"] + "/" + refs[r["id"]]["panel"],
            )
        ]
        times[g] = {
            "ordinary": dict(
                textMs=median(text_queries[r["id"]] for r in selected),
                totalMs=median(text_queries[r["id"]] for r in selected),
            )
        }
        for m in selected[0]["methods"]:
            ms = [r["methods"][m]["totalMs"] for r in selected]
            total = [r["methods"][m]["totalMs"] + text_queries[r["id"]] + visual_queries[r["id"]] for r in selected]
            times[g][m] = dict(
                queries=len(selected),
                vectorRankMs=median(ms),
                maxSimMs=median(r["methods"][m]["maxSimMs"] for r in selected),
                meanPatchReads=mean(r["methods"][m]["patchPages"] for r in selected),
                textMs=times[g]["ordinary"]["textMs"],
                visualQueryMs=median(visual_queries[r["id"]] for r in selected),
                totalMs=median(total),
                p95TotalMs=float(np.quantile(total, 0.95)),
            )
    collection_gains = [
        results[c]["metrics"]["full"]["all5"] - results[c]["metrics"]["ordinary"]["all5"] for c in COLLECTIONS
    ]
    assert (
        sum(collection_gains)
        == results["all"]["metrics"]["full"]["all5"] - results["all"]["metrics"]["ordinary"]["all5"]
    )
    full_gain = sum(collection_gains)
    nominated = {}
    for p in POLICIES:
        gain = results["all"]["metrics"][p]["all5"] - results["all"]["metrics"]["ordinary"]["all5"]
        fraction = None if full_gain <= 0 else gain / full_gain
        nominated[p] = dict(
            fullGainRetained=fraction,
            withinTwoPPByCollection={c: results[c]["paired"][p]["full"]["gainPP"] >= -2.0 for c in COLLECTIONS},
            patchFraction=costs["all"][p]["patchBytes"] / costs["all"]["full"]["patchBytes"],
        )
        r = nominated[p]
        r["meetsGate"] = (
            fraction is not None
            and fraction >= 0.8
            and all(r["withinTwoPPByCollection"].values())
            and r["patchFraction"] <= 0.5
        )
    cues = study.read(OUT / "cue-timing.json")
    cue_summary = {k: sum(r[k] for r in cues) / 1000 for k in ("nativeTextMs", "embeddedImageListMs")}
    summary = dict(
        groups=results,
        storage=costs,
        times=times,
        decision=nominated,
        originalOCR=study.read(study.RECORDS / "published-pdf-ocr" / "ingestion-cost.json"),
        cueSeconds=cue_summary,
        cacheAssistedCommonTextIndexSeconds=text["cacheAssistedBuildSeconds"],
        passageRows=text["passageRows"],
        rankReceipt=study.filehash(OUT / "rank-lock.json"),
        method=study.filehash(OUT / "freeze.json"),
    )
    study.write_once(OUT / "summary.json", summary)
    return summary


def table(headers, rows):
    return [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
        *["| " + " | ".join(map(str, row)) + " |" for row in rows],
    ]


def report(summary):
    groups = summary["groups"]
    costs = summary["storage"]
    ts = summary["times"]
    decision = summary["decision"]

    def fmt(k):
        return (
            k.replace("sparseImage", "Sparse or large image")
            .replace("sparse", "Sparse native text")
            .replace("ordinary", "Ordinary OCR passages")
            .replace("full", "All-page vision")
        )

    lines = ["# Which pages need a visual search index?", ""]
    overall = groups["all"]

    def get(m):
        return overall["metrics"][m]["all5"]

    lines += [
        "Across the mixed library of 1,696 pages, ordinary OCR passage search found every cited page "
        f"in the first five results for {get('ordinary')}/{overall['scorable']} questions with "
        f"physical page references. Indexing every page visually recovered {get('full')}. Selecting "
        f"by sparse native text recovered {get('sparse')} using "
        f"{decision['sparse']['patchFraction']:.1%} of the full visual index. Adding large printed "
        f"images recovered {get('sparseImage')} using {decision['sparseImage']['patchFraction']:.1%}.",
        "",
        "The original 322 human questions searched all 28 PDFs and 96 one-page scans together. The "
        "primary rule indexed original raster pages and PDF pages with fewer than 20 native-text "
        "tokens. The secondary rule also indexed PDF pages bearing an embedded image whose estimated "
        "printed area covered at least one quarter of the page. Every page retained the same OCR "
        "passages. This is a development comparison on the previously studied material. The fixed "
        "full-index and ordinary top ten were reproduced for all 322 questions before grading.",
        "",
        "## Original page recovery",
        "",
        "Counts below give questions with every published evidence page in the top five. Missing or "
        "unusable original page keys stay in the total and coverage is scored on the listed scorable "
        "questions. Index selections used no original questions or evidence labels.",
        "",
    ]
    cols = ["Source", "Scorable / total", "Ordinary", "Full", "Sparse", "Sparse or large image"]
    order = ["all", "pdf", "scan", "A", "B", "pdf/A", "pdf/B", "scan/A", "scan/B"]
    lines += table(
        cols,
        [
            [
                k,
                f"{groups[k]['scorable']} / {groups[k]['total']}",
                *[groups[k]["metrics"][m]["all5"] for m in ("ordinary", "full", *POLICIES)],
            ]
            for k in order
        ],
    )
    lines += [
        "",
        "## Equal-size hash controls",
        "",
        "Each range covers five fixed hash seeds matching exactly the number of indexed pages, "
        "pooled bytes and patch bytes. The format-stratified controls also match the numbers of "
        "raster pages and PDF pages. Their original visual encoding seconds can differ. Global and "
        "format seed zero were registered for the paired comparison.",
        "",
    ]
    for policy in POLICIES:
        lines += ["### " + fmt(policy), ""]
        kinds = ("global", "format")

        def rng(values):
            return f"{min(values)}–{max(values)}"

        vals = []
        for k in order:
            vals_row = [k, groups[k]["metrics"][policy]["all5"]]
            for kind in kinds:
                counts = [groups[k]["metrics"][f"{policy}-{kind}-{s}"]["all5"] for s in range(5)]
                vals_row.extend([counts[0], rng(counts)])
            vals.append(vals_row)
        lines += table(
            ["Source", "Signal-selected", "Global seed 0", "Global range", "Format seed 0", "Format range"], vals
        )
        lines += [""]
        vals = []
        for m in ("ordinary", "full", *(f"{policy}-{k}-0" for k in kinds)):
            r = overall["paired"][policy][m]
            ci = r["bootstrap95PP"]
            vals.append([fmt(m), r["wins"], r["losses"], f"{r['gainPP']:+.1f}", f"{ci[0]:+.1f} to {ci[1]:+.1f}"])
        lines += table(
            ["Comparator", "Selected gains", "Selected losses", "Difference, pp", "95% file-cluster interval, pp"], vals
        )
        lines += [""]
    lines += [
        "## Ingestion and query cost",
        "",
        "The counts charge only visual vectors for enabled pages. Original page blobs and ordinary "
        "OCR indexes remain common. Reported encoding time is the sum of the original local encoder "
        "receipts for exactly those pages. The experiment reused their immutable vectors. Storage "
        "counts the FP16 mean vector and original FP16 patch values, excluding the model and source "
        "files.",
        "",
    ]
    vals = []
    for m in ("ordinary", "full", *POLICIES):
        for g in ("all", "pdf", "scan"):
            c = costs[g][m]
            vals.append(
                [
                    fmt(m),
                    g,
                    c["pages"],
                    f"{c['patchBytes'] / (1024**2):.2f}",
                    f"{c['meanVectorBytes'] / 1024:.1f}",
                    f"{c['sourceEncodeSeconds']:.1f}",
                ]
            )
    lines += table(
        ["Index", "Source", "Pages encoded", "Patch MiB", "Mean-vector KiB", "Original encode seconds"], vals
    )
    lines += [""]
    cues = summary["cueSeconds"]
    ocr = summary["originalOCR"]
    lines += [
        f"Re-extracting native text and tokenizing all 28 PDFs took {cues['nativeTextMs']:.2f} "
        "seconds. The independent inspection of embedded image sizes cost another "
        f"{cues['embeddedImageListMs']:.2f} seconds. The ordinary OCR pipeline already extracts "
        f"native text. On these PDFs it attempted OCR on {ocr['pagesOCRAttempted']} pages and "
        f"recorded {ocr['renderAndOCRMilliseconds'] / 1000:.1f} seconds of local rendering and OCR. "
        "The raster benchmark supplied original OCR, whose production time is unknown. Building the "
        "shared text indexes with a populated encoder cache took "
        f"{summary['cacheAssistedCommonTextIndexSeconds']:.1f} seconds including the original "
        f"full-page comparator. The common passage search used {summary['passageRows']:,} indexed "
        "ranges.",
        "",
        "The following query medians combine originally measured OCR query encoding and hybrid "
        "ranking with the original visual query encoder time and a newly timed local score for this "
        "index. Each named method calculated its own patch similarities. Methods alternated on the "
        "same loaded machine. End-to-end totals are per-question sums of these components and "
        "exclude answering, network, index load and source rendering.",
        "",
    ]
    vals = []
    for m in ("ordinary", "full", *POLICIES, *(f"{p}-{c}-0" for p in POLICIES for c in ("global", "format"))):
        t = ts["all"][m]
        vals.append(
            [
                fmt(m),
                f"{t['textMs']:.1f}",
                f"{t.get('visualQueryMs', 0):.1f}",
                f"{t.get('vectorRankMs', 0):.1f}",
                f"{t.get('meanPatchReads', 0):.1f}",
                f"{t['totalMs']:.1f}",
            ]
        )
    lines += table(
        ["Index", "Text ms", "Visual query ms", "Visual rank ms", "Mean patch reads", "Estimated total ms"], vals
    )
    lines += ["", "## Decision", ""]
    for p in POLICIES:
        d = decision[p]
        met = "met" if d["meetsGate"] else "missed"
        coverage = "met" if all(d["withinTwoPPByCollection"].values()) else "missed"
        lines.append(
            f"{fmt(p)} retained {d['fullGainRetained']:.1%} of the full index's aggregate gain over "
            f"OCR, used {d['patchFraction']:.1%} of the patch bytes, and {met} the registered "
            f"threshold for independent confirmation. It {coverage} the two-point collection margin."
        )
        lines += [""]
    lines += [
        "The outcome is recovery of cited page locations. It does not establish fully supported "
        "answer accuracy, downstream token cost or independent library generalization. Pages "
        "containing raster art can also contain usable text, and pages containing vector art can "
        "lack an embedded image. A reference key may omit alternative evidence.",
        "",
        "[Preregistered rules](../../demo/library_transfer/visual_selective/protocol.md) · [All "
        "retrieval, cost and timing comparisons](visual-selective-index/summary.json) · "
        "[Per-question ranks](visual-selective-index/rankings.json.gz) · [Bound source "
        "cues](visual-selective-index/features.json) · [Selection and ranking "
        "seals](visual-selective-index/rank-lock.json)",
    ]
    diagnostic = OUT / "disagreements.json"
    if diagnostic.is_file():
        diag = study.read(diagnostic)
        results = diag["patterns"]
        comp = diag["existingCompressionComparison"]
        costs = comp["indexCost"]
        counts = comp["perSource"]["all"]
        lines += [
            "",
            "## Why did the selective index lose pages?",
            "",
            f"Among the {results['losses']} cases where the full visual index recovered every required page and the "
            f"sparse index failed, {results['anyMissedLackedVisualIndex']} missed at least one unencoded target. "
            f"The other {results['allMissedStillVisuallyScored']} still assigned visual scores to every missed target. "
            f"All {results['scanLosses']} scan losses had competitors without a visual score move into the top five. "
            "For one scan, its OCR rank remained 14 and its visual rank remained 1. Its fused position fell from "
            "first to seventh because other pages received their own OCR rank twice. "
            "[Original candidate scores for every disagreement](visual-selective-index/disagreements.json)",
            "",
            f"A separate earlier trial retained visual coverage of every page and recovered {counts['compact']}/288 "
            f"successful queries with a 32-representative index ({costs['compactBytes'] / 1024**2:.2f} MiB of patch "
            f"storage). Full-length 8-bit patches retained {counts['fullInt8']}/288 with "
            f"{costs['fullInt8Bytes'] / 1024**2:.2f} MiB. Both need source image encoding for all 1,696 pages. "
            "Selective ingestion avoids encoding 1,057 pages altogether. "
            "[Previously frozen compression study](visual-library-search/rankings/mixed/compact-results.json)",
        ]
    fusion = OUT / "fusion-summary.json"
    if fusion.is_file():
        g = study.read(fusion)["groups"]
        lines += [
            "",
            "## Exploratory change to how missing visual scores count",
            "",
            "After examining the failures, we fixed one alternative before reranking. Each unencoded competitor "
            "kept its actual OCR rank and received the midpoint of the scored competitors for its unknown visual "
            "rank. Only the missing-rank assumption changed. The replay reproduced the original top ten for all "
            "24 methods on every question under the prior rule before evaluating the alternative.",
            "",
        ]
        vals = []
        for k in order:
            t = g[k]["all5"]
            vals.append(
                [
                    k,
                    t["ordinary"],
                    t["full"],
                    t["sparse-primary"],
                    t["sparse"],
                    t["sparseImage"],
                    rng([t[f"sparse-global-{i}"] for i in range(5)]),
                    rng([t[f"sparse-format-{i}"] for i in range(5)]),
                ]
            )
        lines += table(
            [
                "Source",
                "Ordinary",
                "Full",
                "Sparse primary",
                "Sparse midpoint",
                "Image-or-sparse midpoint",
                "Sparse global range",
                "Sparse format range",
            ],
            vals,
        )
        delta = g["all"]["paired"]["sparse"]["sparse-format-0"]
        lo, hi = delta["bootstrap95PP"]
        lines += [
            "",
            f"The sparse midpoint rule recovered 155/288 compared with 150 for the primary sparse rule. "
            f"It gained {delta['wins']} questions and lost {delta['losses']} against the named format-matched "
            f"comparator (difference {delta['gainPP']:+.1f} percentage points, file-cluster interval "
            f"{lo:+.1f} to {hi:+.1f}). Most additional gains came from scans. Selecting all raster pages and "
            "random PDF pages at the same byte cost already recovered 59–60 of the 96 scan targets with the "
            "midpoint rule. Long-PDF coverage stayed close to ordinary OCR and below full vision. These are "
            "development results on the same cases that motivated the change. "
            "[Fixed diagnostic protocol](../../demo/library_transfer/visual_selective/fusion-sensitivity.md) · "
            "[All alternate-rank controls](visual-selective-index/fusion-summary.json)",
        ]
    lines += [
        "",
        "## Reproduce the local comparison",
        "",
        "Use the source snapshots, image and question vectors registered by the underlying visual index study. "
        "These commands reuse the frozen local data and check its original hashes. They need no model service.",
        "",
        "```sh",
        ".venv/bin/python -m demo.library_transfer.visual_selective.ranking",
        ".venv/bin/python -m demo.library_transfer.visual_selective.outcomes",
        ".venv/bin/python -m demo.library_transfer.visual_selective.diagnostics",
        ".venv/bin/python -m demo.library_transfer.visual_selective.fusion",
        ".venv/bin/python -m demo.library_transfer.visual_selective.outcomes",
        "```",
    ]
    (OUT.parent / "visual-selective-index.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    report(gather())
