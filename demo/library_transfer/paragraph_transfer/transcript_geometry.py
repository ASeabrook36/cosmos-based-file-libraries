"""Describe discussion-label breadth and assess content precision, with source-only thresholds locked first."""

import bisect
import gzip
import json
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.numbered_prose.score import merged
from demo.library_transfer.paper_tree.nodes import Source

from . import labels, search, validated
from .fetch import OUT


def fully_visible(chars, frame):
    starts, ends = chars
    return sum(max(0, bisect.bisect_right(ends, b) - bisect.bisect_left(starts, a)) for a, b in frame)


def main(plan=False):
    original = [f for f in study.read(OUT / "neutral.json") if f["family"] == "qmsum"]
    keys = labels.source_keys(original)
    geometry = []
    scored = []
    for f in original:
        doc = f["document"]
        source = Source((OUT / "corpus" / doc).read_bytes().decode())
        items = (
            {
                r["id"]: r["views"]
                for r in json.loads(gzip.decompress((OUT / f["panel"] / "qmsum" / (doc + ".json.gz")).read_bytes()))[
                    "rows"
                ]
            }
            if not plan
            else {}
        )
        for q in f["questions"]:
            k = keys[doc, q["id"]]
            groups, union = validated.local_tokens(source, k)
            all_content = validated.local_tokens(
                source, {"intervals": [[0, len(k["content"]) - 1]], "content": k["content"]}
            )[1]
            geometry.append(
                dict(
                    id=q["id"],
                    doc=doc,
                    panel=f["panel"],
                    sourceTurns=len(k["content"]),
                    intervals=len(groups),
                    selectedTurns=sum(b - a + 1 for a, b in k["intervals"]),
                    goldContentTokens=len(union[0]),
                    totalContentTokens=len(all_content[0]),
                )
            )
            if plan:
                continue
            by = {}
            for arm, v in items[q["id"]].items():
                cap = int(arm.split("/")[-1])
                frame = merged(v["ranges"], source.text)
                relevant = fully_visible(union, frame)
                visible = fully_visible(all_content, frame)
                measures = dict(
                    relevant=relevant,
                    sourceContent=visible,
                    sourcePrecision=relevant / visible if visible else 0,
                    relevantFractionOfBudget=relevant / cap,
                )
                for threshold in (40, 80, 160, 320):
                    measures["interval" + str(threshold)] = mean(
                        fully_visible(g, frame) >= min(threshold, len(g[0])) for g in groups
                    )
                by[arm] = measures
            scored.append(dict(id=q["id"], doc=doc, panel=f["panel"], views=by))
    if plan:
        study.write_once(
            OUT / "transcript-sensitivity-plan.json",
            dict(
                source=study.filehash(OUT / "neutral-lock.json"),
                code=study.filehash(Path(__file__)),
                reason="After examining only original discussion labels, 93 of 94 questions have one named interval. "
                "Preserve the original 40-token primary, and add a full-content precision calculation and "
                "80/160/320-token threshold sensitivities against the same original discourse intervals.",
                geometry=geometry,
            ),
        )
        print(
            "Gold discussion",
            len(geometry),
            "median turns",
            median(r["selectedTurns"] for r in geometry),
            "median tokens",
            median(r["goldContentTokens"] for r in geometry),
            flush=True,
        )
        return
    fixed = study.read(OUT / "transcript-sensitivity-plan.json")
    assert fixed["code"] == study.filehash(Path(__file__)) and fixed["geometry"] == geometry
    summary = {}
    for arm in search.ARMS:
        for cap in search.CAPS:
            typ = arm + "/" + str(cap)
            vals = [s["views"][typ] for s in scored]
            summary[typ] = {k: round(mean(v[k] for v in vals), 5) for k in vals[0]}
    study.write_once(validated.DEST / "transcript-precision.json", dict(summary=summary, rows=scored))
    md = [
        "# How much of the original discussion did the reader actually reach?",
        f"Of {len(geometry)} original questions, {sum(r['intervals'] == 1 for r in geometry)} have one published "
        f"discussion interval. Their median annotated extent is {median(r['selectedTurns'] for r in geometry):g} "
        f"speaker turns and {median(r['goldContentTokens'] for r in geometry):g} original content tokens. "
        "A forty-token hit can identify part of a discussion. The secondary checks below quantify how much of what "
        "the model received came from that discussion and how often it reached higher thresholds.",
        table(
            [
                "Reader",
                "Mean complete relevant tokens",
                "Share of received content relevant",
                "Intervals at 40 / 80 / 160 / 320 tokens",
            ],
            [
                [
                    a,
                    s["relevant"],
                    s["sourcePrecision"],
                    " / ".join(str(s["interval" + str(t)]) for t in (40, 80, 160, 320)),
                ]
                for a in search.ARMS
                for s in [summary[a + "/900"]]
            ],
        ),
    ]
    (validated.DEST / "transcript-precision.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    import sys

    main("--plan" in sys.argv)
