"""Count frozen independent profile comparisons and verified transformer-free serving traces."""

from collections import defaultdict
from statistics import median

import numpy as np

from demo.library_transfer.eval import study

from .field import OUT, PANELS
from .ingest import binary_root


def bound_membership(panel):
    path = OUT / panel / "membership.json"
    values = study.read(path)
    data = np.asarray(values["real"], dtype="<i4").tobytes()
    binary = binary_root(panel) / "membership.i32"
    assert len(data) == study.read(OUT / panel / "installation.json")["membershipBytes"]
    if not binary.exists():
        binary.write_bytes(data)
    assert binary.read_bytes() == data
    return dict(bytes=len(data), sha256=study.filehash(binary), source=study.filehash(path))


def generate(summarize, table):
    methods = [
        "plainFusionNear",
        "sectionLearnedNear",
        "sectionPrintedNear",
        "shiftedSectionsNear",
        "sectionDiversityNear",
    ]
    sections = {}
    allrows = []
    size = {}
    cost = {}
    membership = {}
    for p in PANELS:
        root = OUT / p / "section-profiles"
        grade = study.read(root / "graded.json")
        assert grade["rank"] == study.filehash(root / "rank-lock.json")
        scopes = defaultdict(list)
        for r in grade["outcomes"]:
            scopes[r["scope"]].append(r)
            scopes[r["scope"] + "/" + r["family"]].append(r)
            if r["scope"] == ("activeFile" if p == "Public40" else "library"):
                allrows.append({**r, "id": p + "/" + r["id"], "doc": p + "/" + r["doc"]})
        sections[p] = {k: summarize(v, ["sectionLearnedNear", "sectionLearned"]) for k, v in scopes.items()}
        size[p] = study.read(root / "installation.json")
        tim = study.read(root / "timing.json")
        membership[p] = bound_membership(p)
        grouped = defaultdict(list)
        for r in tim:
            grouped[r["scope"] + "/" + r["method"]].append(r["extraRetrievalMs"])
        cost[p] = {k: median(v) for k, v in grouped.items()}
    allcases = summarize(allrows, ["sectionLearnedNear", "sectionLearned"])
    vals = []
    for p in PANELS:
        natural = "activeFile" if p == "Public40" else "library"
        res = sections[p][natural]
        d = res["paired"]["sectionLearnedNear"]["plainFusionNear"]
        r = size[p]["sectionLearned"]
        vals.append(
            [
                p,
                *[res["totals"][m]["complete"] for m in methods],
                f"{d['gains']} / {d['losses']}",
                d["changedSourceViews"],
                f"{r['indexBytes'] / 1024:.1f}",
                f"{r['buildSeconds']:.2f}",
                f"{cost[p][natural + '/sectionLearnedNear']:.2f}",
            ]
        )
    add = [
        "",
        "## Exploratory section vocabularies",
        "",
        "The previous test indexed heading words. This supplementary test used the learned vocabulary of every "
        "passage inside an actual source section. It averaged the weights and kept the strongest 128 terms per "
        "section. It preserved the ordinary first hit and opened up to two other sections corroborated by the "
        "top 24 ordinary fused results. A control moved the section boundaries half a file and recomputed the "
        "profiles. Another kept only printed words with their learned weights. The diversity control picked "
        "successive distinct original sections using the unchanged passage score.",
        "",
    ]
    add += table(
        [
            "Panel",
            "Plain + nearby",
            "Body profile",
            "Printed profile",
            "Shifted boundaries",
            "Diversity only",
            "Gained / lost vs plain",
            "Changed packets",
            "Additional profile KiB",
            "Build s",
            "Extra query ms",
        ],
        vals,
    )
    aa = allcases["paired"]["sectionLearnedNear"]["plainFusionNear"]
    ci = aa["fileCluster95PP"]
    case_count = len({r["id"] for r in allrows})
    add += [
        "",
        f"Across these panels the section-body reader changed {aa['changedSourceViews']} of {case_count} "
        f"openings. It recovered complete evidence on {aa['gains']} additional case and lost {aa['losses']} compared "
        "with plain fusion "
        f"(source-clustered difference interval {ci[0]:+.1f} to {ci[1]:+.1f} percentage points). This exploratory "
        "comparison reused learned passage weights and required no new document encoding. The outcome combines "
        "different original reference tasks. Each panel and family is reported separately in the receipts. "
        "[Development protocol](../../demo/library_transfer/sparse_fields/section-supplement.md) · "
        "[Section and word-serving comparisons](learned-sparse-fields/supplements.json)",
    ]
    t = study.read(OUT / "tokenizer-only-serving.json")
    assert t["queryAssets"]["encoderModules"] == []
    groups = defaultdict(lambda: defaultdict(list))
    paired = {}
    for r in t["paired"]:
        groups[r["panel"], r["scope"]][r["arm"]].append(r["ms"])
        key = (r["panel"], r["id"], r["scope"], r["rep"], r["arm"].removesuffix("Near") != r["arm"])
        paired.setdefault(key, {})[r["arm"].removesuffix("Near")] = r["ms"]
    assert all(set(v) == {"hybrid", "sparse"} for v in paired.values())
    timings = {}
    values = []
    for p in PANELS:
        timings[p] = {}
        for scope in ("library", "activeFile"):
            gg = groups[p, scope]
            pairs = [v for (pan, q, sc, rep, near), v in paired.items() if pan == p and sc == scope and near]
            timings[p][scope] = {
                m: dict(n=len(xs), p50Ms=median(xs), p95Ms=float(np.quantile(xs, 0.95))) for m, xs in gg.items()
            }
            diffs = [v["hybrid"] - v["sparse"] for v in pairs]
            timings[p][scope]["pairedNear"] = dict(
                count=len(pairs), medianSavingMs=median(diffs), sparseFaster=sum(d > 0 for d in diffs)
            )
        scope = "activeFile" if p == "Public40" else "library"
        rr = timings[p][scope]
        a = rr["hybridNear"]
        b = rr["sparseNear"]
        cmp = rr["pairedNear"]
        values.append(
            [
                p,
                f"{a['p50Ms']:.1f} / {a['p95Ms']:.1f}",
                f"{b['p50Ms']:.1f} / {b['p95Ms']:.1f}",
                f"{cmp['medianSavingMs']:.1f}",
                f"{cmp['sparseFaster']} / {cmp['count']}",
            ]
        )
    detail = dict(
        sections=sections,
        pooledSections=allcases,
        sectionCosts=cost,
        sectionSizes=size,
        scopeMapping=membership,
        serving=timings,
        servingReceipt=study.filehash(OUT / "tokenizer-only-serving.json"),
        sourceSeal=study.filehash(OUT / "freeze.json"),
    )
    study.write_once(OUT / "supplements.json", detail)
    add += [
        "",
        "## Actual search without loading the document encoder",
        "",
        f"The standalone sparse reader loaded only the tokenizer and published query weights "
        f"({t['queryAssets']['weightBytes'] / 1024**2:.2f} MiB, {t['setupSeconds']:.2f} seconds startup). The actual "
        "serving test used a directory containing only those two assets. Neither the sparse query process nor its "
        "search algorithm loads the document encoder. Each reported ordinary lookup ran the actual MiniLM query "
        "encoder. Both readers verified original file bytes again before returning a citation.",
        "",
        f"All {len(t['paired']):,} true lookups across {sum(x['questions'] for x in t['panels'].values())} original "
        "questions reproduced their corresponding complete frozen packets byte-for-byte. The timing comparison "
        "alternated order for three repeats, both reading modes and both scopes after warmup. The table shows "
        "nearby readings in each original task setting. The ordinary and sparse methods can return different "
        "evidence. Accuracy and source-build costs above determine whether the quicker lookup is acceptable.",
        "",
    ]
    add += table(
        ["Panel", "Ordinary p50 / p95 ms", "Sparse p50 / p95 ms", "Median paired saving ms", "Sparse faster / trials"],
        values,
    )
    add += [
        "",
        "[Raw alternated timings and setup receipts](learned-sparse-fields/tokenizer-only-serving.json) · "
        "[Local query-only reader](../../demo/library_transfer/sparse_fields/README.md)",
    ]
    rows = []
    panel_counts = {}
    for panel in PANELS:
        primary = study.read(OUT / panel / "graded.json")["outcomes"]
        scoped = [r for r in primary if r["scope"] == ("activeFile" if panel == "Public40" else "library")]
        panel_counts[panel] = summarize(scoped, ["sparseNear"])["paired"]["sparseNear"]["hybridNear"]
        rows.extend({**r, "id": panel + "/" + r["id"], "doc": panel + "/" + r["doc"]} for r in scoped)
    pooled = summarize(rows, ["sparseNear"])
    d = pooled["paired"]["sparseNear"]["hybridNear"]
    lo, hi = d["fileCluster95PP"]
    study.write_once(OUT / "serving-tradeoff.json", dict(pairedByPanel=panel_counts, pooled=pooled))
    add += [
        "",
        f"The sparse nearby reader recovered every designated source in "
        f"{pooled['totals']['sparseNear']['complete']}/{pooled['totals']['sparseNear']['eligible']} "
        f"scorable cases, compared with {pooled['totals']['hybridNear']['complete']} for ordinary nearby search. "
        f"It gained {d['gains']} cases and lost {d['losses']}. The file-cluster interval for the change was "
        f"{lo:+.1f} to {hi:+.1f} percentage points across the different reference tasks. U1 gained five and U2 "
        "lost three. This evidence supports a speed option that can be measured on a new library. It provides "
        "no general accuracy or answer-token saving. "
        "[Paired retrieval changes](learned-sparse-fields/serving-tradeoff.json)",
    ]
    return add
