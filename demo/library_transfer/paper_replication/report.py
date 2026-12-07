"""Score all frozen source packets and comparable full native outcomes without selective exclusions."""

import argparse
import gzip
import json
from statistics import mean, median
from unittest.mock import patch

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_tree import score as grading
from demo.library_transfer.paper_tree.score import interval

from .selection import OUT

SELECTED = (
    "authorSection",
    "matchedSection",
    "tokenMatchedSection",
    "paragraphMatchedSection",
    "fixed500",
    "fixed5000",
    "leafOnly",
    "authorAllLevels",
    "wholeAuthorSection",
    "authorTree",
    "authorTitledLeafTree",
    "matchedTree",
)


def source(panel):
    root = OUT / "inputs" / panel
    gold = json.loads((root / "crossline-source-key.json").read_text())
    aux = json.loads((root / "source-annotations.json").read_text())
    rows = json.loads((root / "selection.json").read_text())
    dest = OUT / "results" / panel
    dest.mkdir(parents=True, exist_ok=True)
    verify = json.loads((OUT / "packets" / (panel + "-complete.json")).read_text())
    assert verify["source"] == sha(OUT / "retrieval-lock.json")
    out = []
    with patch.object(grading, "PAPERS", root):
        for q in rows:
            uid = q["id"]
            p = OUT / "packets" / panel / (uid + ".json.gz")
            assert sha(p) == verify["files"][p.name]
            data = json.loads(gzip.decompress(p.read_bytes()))
            q2 = {**q, "category": q["stratum"], "split": q["sourceSplit"]}
            main = grading.score(q2, data, gold[uid])
            alt = grading.score(q2, data, [a for a in aux[uid]["annotations"] if a["target"]])
            assert all(main["results"][a]["highlights"] is not None for a in main["results"])
            out.append(
                dict(
                    id=uid,
                    topic=q["topic"],
                    stratum=q["stratum"],
                    paper=q["paper"],
                    nested=data["nested"],
                    boolean=any(a["boolean"] is not None for a in gold[uid]),
                    results=main["results"],
                    anyHumanTarget={k: v["highlights"] for k, v in alt["results"].items()},
                )
            )
    save(dest / "source-scores.json", out)
    return out


def pack_report():
    available = [panel for panel in ("A", "B") if (OUT / "results" / panel / "source-scores.json").exists()]
    groups = {p: json.loads((OUT / "results" / p / "source-scores.json").read_text()) for p in available}
    if len(groups) == 2:
        groups["both"] = groups["A"] + groups["B"]
    rows = []
    pairs = []
    for p, rs in groups.items():
        subsets = {
            "all": rs,
            "original 32 per split": [r for r in rs if r["stratum"] != "explicit two-factor supplement"],
        }
        for label in sorted({r["stratum"] for r in rs}):
            subsets[label] = [r for r in rs if r["stratum"] == label]
        for label, group in subsets.items():
            for cap in (900, 5500):
                for arm in SELECTED:
                    key = f"{arm}/{cap}"
                    x = [r["results"][key] for r in group]
                    rows.append(
                        dict(
                            panel=p,
                            group=label,
                            budget=cap,
                            arm=arm,
                            n=len(x),
                            proof=sum(v["highlights"] for v in x),
                            anyOfficial=sum(r["anyHumanTarget"][key] for r in group),
                            tokens=round(mean(v["tokens"] for v in x), 1),
                            medianMS=round(median(v["ms"] for v in x), 2),
                        )
                    )
                    if arm in ("authorSection", "authorAllLevels"):
                        for control in (
                            "matchedSection",
                            "tokenMatchedSection",
                            "paragraphMatchedSection",
                            "fixed500",
                            "fixed5000",
                            "leafOnly",
                        ):
                            d = [
                                int(r["results"][key]["highlights"])
                                - int(r["results"][f"{control}/{cap}"]["highlights"])
                                for r in group
                            ]
                            pairs.append(
                                dict(
                                    panel=p,
                                    group=label,
                                    budget=cap,
                                    arm=arm,
                                    control=control,
                                    n=len(d),
                                    wins=d.count(1),
                                    losses=d.count(-1),
                                    points=round(100 * mean(d), 2),
                                    interval=interval(d),
                                )
                            )
    md = [
        "# Direct authors’ sections on two independent QASPER paper samples",
        "Each question identifies an active paper for every reader and has a complete textual human "
        "evidence annotation. "
        "Selection preserved the initial pools and included explicitly two-part questions before "
        "retrieval. The two splits "
        "have disjoint paper titles, body and abstract fingerprints. The source key accepts "
        "alternative published proof "
        "locations. The all-reference sensitivity also permits a complete published proof for a "
        "different human answer.",
    ]
    for cap in (900, 5500):
        md += [
            f"## {cap:,} rendered tokens",
            table(
                [
                    "Panel",
                    "Reader",
                    "Complete canonical evidence",
                    "Any human target",
                    "Mean tokens",
                    "Median query ms",
                ],
                [
                    [r["panel"], r["arm"], f"{r['proof']}/{r['n']}", r["anyOfficial"], r["tokens"], r["medianMS"]]
                    for r in rows
                    if r["budget"] == cap and r["group"] == "all"
                ],
            ),
        ]
    md += [
        "## Paired source differences",
        table(
            ["Panel", "Budget", "Candidate / control", "Wins / losses", "Net pp [95% paper bootstrap]"],
            [
                [
                    r["panel"],
                    r["budget"],
                    r["arm"] + " / " + r["control"],
                    f"{r['wins']} / {r['losses']}",
                    f"{r['points']} {r['interval']}",
                ]
                for r in pairs
                if r["group"] == "all" and r["arm"] == "authorSection"
            ],
        ),
        "The paragraph-preserving control keeps full original paragraphs and the original "
        "paragraph-count distribution per section. "
        "The token-matched control retains token-length distribution; the original shifted control "
        "retains character lengths. "
        "All three maintain original document text and order while moving index boundaries. Whole "
        "authored sections are distinct from automatic expansion of small hits.",
    ]
    out = OUT / "results"
    version = "-".join(available)
    save(out / ("source-" + version + ".json"), dict(rows=rows, pairs=pairs))
    (out / ("source-" + version + ".md")).write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("panel", choices=("A", "B"))
    a = p.parse_args()
    source(a.panel)
    pack_report()
