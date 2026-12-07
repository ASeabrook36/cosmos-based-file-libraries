"""Replay the actual source receipts and compare heterogeneous human evidence endpoints per family."""

import bisect
import gzip
import json
from functools import partial
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.numbered_prose.score import cluster, merged
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import labels, search
from .fetch import OUT

PRIMARY = {"squad": "shortAll", "qasper": "highlightAll", "qmsum": "discussionIntervals"}


def score_semantic(proofs, shown):
    def cover(interval):
        lo, hi = interval
        return any(a <= lo and hi <= b for a, b in shown)

    metrics = {}
    for name, variants in proofs.items():
        rates = [
            sum(any(all(map(cover, chain)) for chain in options) for options in groups) / len(groups)
            for groups in variants
            if groups
        ]
        metrics[name + "All"] = int(max(rates) == 1) if rates else None
        metrics[name + "Fraction"] = max(rates) if rates else None
        metrics[name + "Any"] = int(max(rates) > 0) if rates else None
    return metrics


def transcript_tokens(src, proof):
    turns = [
        src.chars[bisect.bisect_left(src.chars, a) : bisect.bisect_left(src.chars, b)] for a, b in proof["content"]
    ]
    spans = sorted({tuple(x) for x in proof["intervals"]})
    groups = [[c for turn in turns[a : b + 1] for c in turn] for a, b in spans]
    groups = [g for g in groups if g]
    combined = [c for i, turn in enumerate(turns) if any(a <= i <= b for a, b in spans) for c in turn]
    return groups, combined


def score_meeting(keys, shown):
    groups, combined = keys
    if not groups:
        return dict(discussionIntervals=None, discussionAll=None, discussionText=None)

    def visible(chars):
        return sum(bisect.bisect_left(chars, b) - bisect.bisect_left(chars, a) for a, b in shown)

    flags = [visible(g) >= min(40, len(g)) for g in groups]
    return dict(
        discussionIntervals=mean(flags), discussionAll=int(all(flags)), discussionText=visible(combined) / len(combined)
    )


def replay():
    search.freeze()
    info = study.read(OUT / "neutral.json")
    for p in "AB":
        for fam in PRIMARY:
            folder = OUT / p / fam
            lock = study.read(folder / "sources-lock.json")
            assert lock["design"] == study.filehash(OUT / "search-design.json")
            assert len(lock["files"]) == sum(d["panel"] == p and d["family"] == fam for d in info)
            assert all(study.filehash(folder / n) == v for n, v in lock["files"].items())
    official = labels.source_keys(info)
    out = []
    docs = []
    for f in info:
        name = f["document"]
        family = f["family"]
        path = OUT / f["panel"] / family / (name + ".json.gz")
        rr = json.loads(gzip.decompress(path.read_bytes()))
        original = (OUT / "corpus" / name).read_bytes()
        assert study.qc.digest(original) == f["sha256"] == rr["source"]
        src = Source(original.decode())
        docs.append(
            dict(
                doc=name,
                family=family,
                panel=f["panel"],
                domain=f["domain"],
                **{k: v for k, v in rr.items() if k not in ("source", "rows")},
            )
        )
        for q in rr["rows"]:
            key = official[name, q["id"]]
            eval_one = (
                partial(score_meeting, transcript_tokens(src, key))
                if family == "qmsum"
                else partial(score_semantic, key)
            )
            row = dict(doc=name, panel=f["panel"], family=family, id=q["id"], views={})
            for arm, v in q["views"].items():
                card = Packet(src, name, v["tokens"])
                rendered = "\n\n".join(card.card(a, b) for a, b in v["ranges"])
                assert study.qc.digest(rendered.encode()) == v["sha256"] and tokens(rendered) == v["tokens"] <= int(
                    arm.split("/")[1]
                )
                frame = merged(v["ranges"], src.text)
                row["views"][arm] = dict(tokens=v["tokens"], ms=v["ms"], **eval_one(frame))
            out.append(row)
    return docs, out


def summaries(rows):
    metrics = {}
    pairs = {}
    for family, primary in PRIMARY.items():
        for panel in ("A", "B", "combined"):
            data = [r for r in rows if r["family"] == family and panel in (r["panel"], "combined")]
            for cap in search.CAPS:
                for arm in search.ARMS:
                    vkey = arm + "/" + str(cap)
                    k = "/".join((family, panel, vkey))
                    values = [r["views"][vkey] for r in data]
                    av = {
                        n: round(mean(z[n] for z in values if z[n] is not None), 5)
                        for n in values[0]
                        if n not in ("tokens", "ms") and any(z[n] is not None for z in values)
                    }
                    metrics[k] = dict(
                        n=len(data),
                        keyed=sum(z[primary] is not None for z in values),
                        **av,
                        meanTokens=round(mean(z["tokens"] for z in values), 2),
                        medianMs=round(median(z["ms"] for z in values), 2),
                    )
                    for treatment in ("paragraph", "bundle"):
                        if treatment == arm:
                            continue
                        akey = treatment + "/" + str(cap)
                        deltas = [
                            (r, r["views"][akey][primary] - r["views"][vkey][primary])
                            for r in data
                            if r["views"][vkey][primary] is not None
                        ]
                        if not deltas:
                            continue
                        va = [x for _, x in deltas]
                        pairs[k + "/" + treatment] = dict(
                            changePP=round(100 * mean(va), 2),
                            wins=sum(d > 0 for d in va),
                            losses=sum(d < 0 for d in va),
                            ties=sum(d == 0 for d in va),
                            **cluster(deltas, "doc"),
                        )
    return metrics, pairs


def main():
    docs, rows = replay()
    metrics, pairs = summaries(rows)
    study.write_once(OUT / "outcomes.json", dict(documents=docs, metrics=metrics, comparisons=pairs, rows=rows))
    body = [
        "# Do original paragraph and turn boundaries improve retrieval on unseen files?",
        "Each question searches its original file. The study uses exact source receipts and human-published "
        "evidence locations. Each family has a different primary endpoint. Articles use the original answer string. "
        "Research papers use an entire set of human-highlighted evidence. Meetings use the fraction of annotated "
        "discussion intervals receiving at least 40 original content tokens, or the whole interval if shorter.",
        table(
            [
                "Family",
                "Files",
                "Queries",
                "Keyed primary",
                "Original source tokens",
                "Original units",
                "Displaced cuts still matching",
            ],
            [
                [
                    f,
                    len(g),
                    metrics[f + "/combined/flat85/900"]["n"],
                    metrics[f + "/combined/flat85/900"]["keyed"],
                    sum(x["sourceTokens"] for x in g),
                    sum(x["units"] for x in g),
                    f"{sum(x['displacedBoundaryOverlap'][0] for x in g)}/{sum(x['displacedBoundaryOverlap'][1] for x in g)}",
                ]
                for f in PRIMARY
                for g in [[x for x in docs if x["family"] == f]]
            ],
        ),
    ]
    for fam, where in PRIMARY.items():
        body += [
            "## " + fam,
            table(
                [
                    "Reader",
                    "A at 900",
                    "B at 900",
                    "Combined at 160 / 450 / 900",
                    "Mean tokens, 900",
                    "Median local ms, 900",
                ],
                [
                    [
                        arm,
                        *[metrics[f"{fam}/{p}/{arm}/900"].get(where) for p in "AB"],
                        " / ".join(str(metrics[f"{fam}/combined/{arm}/{c}"].get(where)) for c in search.CAPS),
                        v["meanTokens"],
                        v["medianMs"],
                    ]
                    for arm in search.ARMS
                    for v in [metrics[f"{fam}/combined/{arm}/900"]]
                ],
            ),
            table(
                [
                    "Original paragraphs/turns compared with",
                    "Change, pp",
                    "Paired gains / losses",
                    "95% source-cluster interval, pp",
                ],
                [
                    [b, v["changePP"], f"{v['wins']} / {v['losses']}", v["pooled95PP"]]
                    for b in ("shifted", "uniform", "flat85", "flat190", "near190", "flat425", "near425")
                    for v in [pairs[f"{fam}/combined/{b}/900/paragraph"]]
                ],
            ),
        ]
    body += [
        "All ordinary readers use the same hybrid ranker and budget. Displaced units have the exact same "
        "word-length distribution as their respective genuine units and preserve every source word, in order. "
        "The uniform-length control has the same number of units. Travel through the "
        "original library, answer generation, "
        "and financial cost were outside this local source test. Timing includes one local query embedding, "
        "the indices used by each method, and original text packing. Closely located ordinary answer strings are "
        "a weaker requirement than complete scientific highlights or recall of a meeting topic. See the JSON for "
        "secondary sentence, paragraph and actual discussion-content coverage."
    ]
    (OUT / "readout.md").write_text("\n\n".join(body) + "\n")
    print("Verified", len(docs), "files and", len(rows), "original questions", flush=True)


if __name__ == "__main__":
    main()
