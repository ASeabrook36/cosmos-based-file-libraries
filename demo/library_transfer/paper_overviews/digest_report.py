"""Grade only completed digest panels against official original-source annotations."""

import json
from statistics import mean, median

import numpy as np

from demo.library_transfer.geometry.report import table

from .digest import NAMES
from .expanded_report import check_highlight
from .freeze import save, sha
from .score import evaluate, ranges
from .select import OUT


def main():
    out = OUT / "digest"
    lock = json.loads((out / "freeze.json").read_text())
    assert sha(OUT / "crossline-source-lock.json") == lock["crossLineSource"]
    keys = json.loads((OUT / "crossline-source-key.json").read_text())
    questions = json.loads((OUT / "selection.json").read_text())["questions"]
    geometry = {r["id"]: r for r in json.loads((OUT / "crossline-geometry.json").read_text())}
    broad = {"paper contribution", "findings or method synthesis", "limitations or future work"}
    scores = []
    for q in questions:
        lines = (OUT / "corpus" / (q["paper"] + ".md")).read_text().splitlines()
        receipt = json.loads((out / "receipts" / (q["id"] + ".json")).read_text())
        anns = keys[q["id"]]
        arms = {}
        for name in NAMES:
            v = receipt["views"][name]
            rs = ranges(v, lines)
            full = check_highlight(anns, rs)
            official = evaluate(anns, rs, lines)
            arms[name] = dict(
                supported=full,
                allParagraphs=official["paragraphs"],
                allLocations=official["locations"],
                allAnswerSpans=official["exactAnswers"],
                tokens=v["tokens"],
                ms=v["retrievalMs"],
            )
        band = geometry[q["id"]]["band"]
        scores.append(
            dict(
                id=q["id"],
                split=q["split"],
                group="Synthesis" if q["category"] in broad else "List",
                band=band,
                arms=arms,
                bytes=receipt["sectionProjectionBytes"],
                sections=receipt["sectionCount"],
            )
        )
    save(out / "source-scores.json", scores)
    totals = []
    pairs = []
    groups = {"All": scores}
    for v in ("train", "dev", "Synthesis", "List"):
        groups[v] = [r for r in scores if r["group"] == v or r["split"] == v]
    for name, group in groups.items():
        for arm in NAMES:
            arr = [r["arms"][arm] for r in group]

            def count(field):
                vals = [r[field] for r in arr if r[field] is not None]
                return f"{sum(vals)}/{len(vals)}"

            totals.append(
                [
                    name,
                    arm,
                    len(group),
                    count("supported"),
                    count("allParagraphs"),
                    count("allLocations"),
                    count("allAnswerSpans"),
                    round(mean(z["tokens"] for z in arr), 1),
                    round(median(z["ms"] for z in arr), 2),
                ]
            )
            for baseline in NAMES[:3]:
                if arm in NAMES[:3]:
                    continue
                diff = np.array(
                    [
                        int(r["arms"][arm]["supported"]) - int(r["arms"][baseline]["supported"])
                        for r in group
                        if r["arms"][arm]["supported"] is not None
                    ]
                )
                sims = np.random.default_rng(20261206).choice(diff, (20000, len(diff)), replace=True).mean(axis=1)
                interval = [round(float(x) * 100, 1) for x in np.quantile(sims, [0.025, 0.975])]
                pairs.append(
                    dict(
                        group=name,
                        arm=arm,
                        baseline=baseline,
                        n=len(diff),
                        wins=int((diff == 1).sum()),
                        losses=int((diff == -1).sum()),
                        deltaPP=round(100 * float(diff.mean()), 1),
                        interval=interval,
                    )
                )
    save(out / "paired.json", pairs)
    md = [
        "# Source-only section digest comparison",
        "Seven same-budget lexical readers searched 85 previously unused papers. The primary score requires "
        "all officially highlighted words in their original locations. This study measures source exposure.",
        table(
            [
                "Sample",
                "Reader",
                "All",
                "Complete highlights",
                "Entire paragraphs",
                "Located paragraphs",
                "Exact extractive targets",
                "Mean packet tokens",
                "Median local query ms",
            ],
            totals,
        ),
        "## Paired effects",
        table(
            ["Grouping", "Reader", "Control", "Scorable", "Wins", "Losses", "Delta pp", "95%"],
            [
                [r["group"], r["arm"], r["baseline"], r["n"], r["wins"], r["losses"], r["deltaPP"], r["interval"]]
                for r in pairs
                if r["group"] == "All"
            ],
        ),
        "Section records: "
        + str(sum(r["sections"] for r in scores))
        + ". Searchable text bytes: "
        + ", ".join(f"{k} {sum(r['bytes'][k] for r in scores):,}" for k in scores[0]["bytes"])
        + ". These counts exclude the equal ordinary passage index and SQLite page overhead.",
    ]
    (out / "readout.md").write_text("\n\n".join(md) + "\n")
    print("\n".join(md[:3]).splitlines()[:12])


if __name__ == "__main__":
    main()
