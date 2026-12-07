"""Replay exact document slices and score published rationale locations only after both retrieval freezes."""

import gzip
import json
import zipfile
from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import search, select


def merged(intervals, text):
    clean = []
    for start, end in sorted(intervals):
        if clean and (start <= clean[-1][1] or not text[clean[-1][1] : start].strip()):
            clean[-1][1] = max(clean[-1][1], end)
        else:
            clean.append([start, end])
    return clean


def score_case(src, locs, sets, view, doc):
    spans = merged(view["ranges"], src.text)
    card = Packet(src, doc, view["tokens"])
    text = "\n\n".join(card.card(i, j) for i, j in view["ranges"])
    assert study.qc.digest(text.encode()) == view["sha256"] and tokens(text) == view["tokens"]
    covered = [all(any(a <= i and j <= b for a, b in spans) for i, j in [locs[k]]) for k in range(len(locs))]
    options = [sum(covered[k] for k in key) / len(key) for key in sets if key]
    v = max(options) if options else None
    return dict(
        fraction=v,
        any=v > 0 if v is not None else None,
        all=v == 1 if v is not None else None,
        tokens=view["tokens"],
        ms=view["ms"],
    )


def release():
    search.freeze()
    for panel in "AB":
        lock = study.read(select.OUT / panel / "receipts-lock.json")
        assert len(lock["files"]) == 32 and lock["design"] == study.filehash(select.OUT / "design.json")
        assert all(study.filehash(select.OUT / panel / "receipts" / k) == v for k, v in lock["files"].items())
    info = study.read(select.OUT / "selection.json")
    with zipfile.ZipFile(select.ZIP) as z:
        upstream = json.loads(z.read("contract-nli/train.json"))
    docids = {str(d["id"]): d for d in upstream["documents"]}
    out = []
    report = []
    for f in info["documents"]:
        doc = f["document"]
        lab = f["panel"]
        r = json.loads(gzip.decompress((select.OUT / lab / "receipts" / (doc + ".json.gz")).read_bytes()))
        d = docids[f["upstream"].split("/")[1]]
        raw = (select.OUT / "corpus" / doc).read_bytes()
        assert study.qc.digest(raw) == r["source"] == f["sourceSHA256"] and raw.decode() == d["text"]
        s = Source(d["text"])
        locs = d["spans"]
        report.append(
            {k: r[k] for k in ["chars", "wordCount", "outlineRanges", "lineShiftEqualsReal", "storage"]}
            | {"document": doc, "panel": lab}
        )
        for item in r["rows"]:
            h = item["hypothesis"]
            annotations = [a["annotations"][h] for a in d["annotation_sets"]]
            choice = {a["choice"] for a in annotations}
            label = next(iter(choice)) if len(choice) == 1 else "Conflicting"
            selections = [a["spans"] for a in annotations] if label in ("Entailment", "Contradiction") else []
            out.append(
                dict(
                    panel=lab,
                    doc=doc,
                    hypothesis=h,
                    label=label,
                    detected=bool(r["outlineRanges"]),
                    views={k: score_case(s, locs, selections, x, doc) for k, x in item["views"].items()},
                )
            )
    return out, report


def cluster(values, group):
    clusters = defaultdict(list)
    for r, delta in values:
        clusters[r[group]].append(delta)
    arr = np.array([sum(v) for v in clusters.values()])
    sizes = np.array([len(v) for v in clusters.values()])
    rng = np.random.default_rng(20261206)
    draw = rng.integers(len(arr), size=(4000, len(arr)))
    p = 100 * arr[draw].sum(axis=1) / sizes[draw].sum(axis=1)
    return dict(
        n=len(arr),
        equalWeightPP=round(100 * mean(mean(v) for v in clusters.values()), 2),
        pooled95PP=[round(float(v), 2) for v in np.quantile(p, [0.025, 0.975])],
    )


def summarize(rows):
    sets = {
        "A": [r for r in rows if r["panel"] == "A"],
        "B": [r for r in rows if r["panel"] == "B"],
        "combined": rows,
        "detected": [r for r in rows if r["detected"]],
        **{c: [r for r in rows if r["label"] == c] for c in ("Entailment", "Contradiction")},
    }
    metrics = {}
    pairs = {}
    for scope, rs in sets.items():
        if not rs:
            continue
        for cap in search.CAPS:
            for arm in search.ARMS:
                key = arm + "/" + str(cap)
                data = [r["views"][key] for r in rs]
                keyed = [v for v in data if v["all"] is not None]
                name = scope + "/" + key
                metrics[name] = dict(
                    n=len(rs),
                    keyed=len(keyed),
                    all=sum(v["all"] for v in keyed),
                    any=sum(v["any"] for v in keyed),
                    meanCoverage=round(mean(v["fraction"] for v in keyed), 4),
                    meanTokens=round(mean(v["tokens"] for v in data), 1),
                    medianLocalMs=round(median(v["ms"] for v in data), 2),
                )
                if arm == "numbered":
                    continue
                k = "numbered/" + str(cap)
                for metric in ("fraction", "any", "all"):
                    z = [
                        (
                            r,
                            int(r["views"][k][metric]) - int(r["views"][key][metric])
                            if metric != "fraction"
                            else r["views"][k][metric] - r["views"][key][metric],
                        )
                        for r in rs
                        if r["views"][key][metric] is not None
                    ]
                    if not z:
                        continue
                    v = [d for _, d in z]
                    pairs[name + "/" + metric] = dict(
                        n=len(z),
                        gains=sum(d > 0 for d in v),
                        losses=sum(d < 0 for d in v),
                        differencePP=round(100 * mean(v), 2),
                        byFile=cluster(z, "doc"),
                        byHypothesis=cluster(z, "hypothesis"),
                    )
    return metrics, pairs


def main():
    rows, docs = release()
    metric, pairs = summarize(rows)
    out = dict(metrics=metric, paired=pairs, documents=docs, labelDistribution=dict(Counter(r["label"] for r in rows)))
    study.write_once(select.OUT / "results.json", out)
    reached = sum(bool(d["outlineRanges"]) for d in docs)
    body = [
        "# Printed outline numbers in unfamiliar agreement transcriptions",
        f"The two disjoint halves contain {len(docs)} agreements, {sum(d['wordCount'] for d in docs):,} words "
        f"and {len(rows)} pairs of original expert hypotheses and files. The parser found a sustained "
        f"source-printed ordinal sequence in {reached} files. All other cases use the identical flat 125-token fallback. "
        f"The release's class counts were {out['labelDistribution']}. Only positive marked evidence has a location. "
        "The source check reopens each original span and replays the hashed rendered receipt.",
        "## Retrieval at 900 rendered tokens",
        table(
            [
                "Reader",
                "A any / all",
                "B any / all",
                "Combined keyed",
                "Combined mean marked coverage",
                "Mean source tokens",
                "Median local ms",
            ],
            [
                [
                    arm,
                    *[f"{m['any']} / {m['all']}" for lab in "AB" for m in [metric[lab + "/" + arm + "/900"]]],
                    v["keyed"],
                    v["meanCoverage"],
                    v["meanTokens"],
                    v["medianLocalMs"],
                ]
                for arm in search.ARMS
                for v in [metric["combined/" + arm + "/900"]]
            ],
        ),
        "## Paired change in the fraction of complete publisher-marked spans",
        table(
            [
                "Control",
                "Budget",
                "A change, pp",
                "B change, pp",
                "Combined change, pp",
                "95% by file",
                "95% by hypothesis",
            ],
            [
                [
                    arm,
                    cap,
                    *[
                        pairs[lab + "/" + arm + "/" + str(cap) + "/fraction"]["differencePP"]
                        for lab in ("A", "B", "combined")
                    ],
                    str(v["byFile"]["pooled95PP"]),
                    str(v["byHypothesis"]["pooled95PP"]),
                ]
                for cap in search.CAPS
                for arm in search.ARMS
                if arm != "numbered"
                for v in [pairs["combined/" + arm + "/" + str(cap) + "/fraction"]]
            ],
        ),
        "The 17 question templates repeat for each agreement, so there are 64 source clusters and at most 17 "
        "hypothesis clusters. Intervals are separate one-way sensitivity estimates. Only the 900-token comparison "
        "was primary. Marked spans can supply multiple alternative explanations; all and any reflect different "
        "coverage thresholds. These numbers measure retrieval in a known agreement and cannot establish answer quality. "
        "The single-pass encoder was local and the run used no serving provider.",
    ]
    (select.OUT / "readout.md").write_text("\n\n".join(body) + "\n")
    print("Verified", len(rows), "question-file pairs and", reached, "numbered sources", flush=True)


if __name__ == "__main__":
    main()
