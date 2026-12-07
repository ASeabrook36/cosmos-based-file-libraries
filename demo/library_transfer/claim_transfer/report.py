"""Aggregate paired original-source retrieval metrics and source-cluster uncertainty."""

from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.claim_evidence.search import BUDGETS, METHODS
from demo.library_transfer.eval import study

from .material import OUT, PANELS
from .trial import sha


def stats(rows, group):
    traceable = [q for q in rows if q["geometry"] != "missing"]
    counts = {}
    for cap in BUDGETS:
        for arm in METHODS:
            k = f"{arm}/{cap}"
            vs = [q["methods"][k] for q in rows]
            counts[k] = dict(
                total=len(rows),
                traceable=len(traceable),
                complete=sum(v["fullProof"] is True for v in vs),
                sourcePresent=sum(v["sourcePresent"] for v in vs),
                medianMs=median(v["ms"] for v in vs),
                meanTokens=mean(v["sourceTokens"] for v in vs),
                medianTokens=median(v["sourceTokens"] for v in vs),
                meanSeedBlocks=mean(v["seedBlocks"] for v in vs),
                seededQuestions=sum(v["seedBlocks"] > 0 for v in vs),
                meanSeedTokens=mean(v["seedTokens"] for v in vs),
                withNonbodyContext=sum(v["contextSeedBlocks"] > 0 for v in vs),
                seedsByKind=dict(Counter(t for v in vs for t in v["seedKinds"])),
            )
    paired = {}
    for cap in BUDGETS:
        for arm in METHODS:
            if arm == "governing":
                continue
            comparisons = [(q["methods"][f"governing/{cap}"], q["methods"][f"{arm}/{cap}"], q) for q in traceable]
            diffs = defaultdict(list)
            for a, b, q in comparisons:
                diffs[(q["panel"], q["document"])].append(int(a["fullProof"]) - int(b["fullProof"]))
            clusters = list(diffs.values())
            ci = None
            if len(clusters) > 1:
                x = np.array([sum(c) for c in clusters])
                sizes = np.array([len(c) for c in clusters])
                rng = np.random.default_rng(int(sha(str((group, cap, arm)))[:12], 16))
                sample = rng.integers(0, len(clusters), size=(3000, len(clusters)))
                ci = np.quantile(x[sample].sum(axis=1) / sizes[sample].sum(axis=1), [0.025, 0.975]).tolist()
            paired[f"{arm}/{cap}"] = dict(
                clusters=len(clusters),
                wins=sum(a["fullProof"] and not b["fullProof"] for a, b, _ in comparisons),
                losses=sum(b["fullProof"] and not a["fullProof"] for a, b, _ in comparisons),
                clusterInterval=ci,
                changed=sum(a["sha256"] != b["sha256"] for a, b, _ in comparisons),
            )
    return dict(
        methods=counts,
        governingAgainst=paired,
        medianCandidates={kind: median(q["candidates"][kind] for q in rows) for kind in ("governing", "bodyOnly")},
    )


def collect():
    qs = [q for panel in PANELS for q in study.read(OUT / panel / "grades.json")["cases"]]
    groups = defaultdict(list)
    for q in qs:
        mn = q["scope"]
        primary = "mixed" if q["panel"] in "AB" else "named"
        pref = f"{mn}/{primary}"
        for name in set(
            [
                pref,
                pref + "/" + q["panel"],
                pref + "/" + q["genre"],
                pref + "/" + q["cohort"],
                pref + "/" + q["geometry"],
                pref + "/" + q["shape"],
            ]
        ):
            groups[name].append(q)
    vals = {k: stats(v, k) for k, v in sorted(groups.items())}
    study.write_once(
        OUT / "summary.json",
        dict(gradeReceipts={p: study.filehash(OUT / p / "grades.json") for p in PANELS}, groups=vals),
    )
    return vals


if __name__ == "__main__":
    g = collect()
    for scope in ("library", "supplied"):
        for cohort in ("mixed", "named"):
            m = g[scope + "/" + cohort]["methods"]
            for c in BUDGETS:
                print(scope, cohort, c, [m[f"{a}/{c}"]["complete"] for a in METHODS], m[f"governing/{c}"]["traceable"])
