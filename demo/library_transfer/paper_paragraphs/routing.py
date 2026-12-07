"""Replay an ingestion-only size rule against the previously frozen equal-cost source receipts."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.numbered_prose.score import cluster
from demo.library_transfer.paragraph_transfer import validated

from . import block_rule, history, prepare, score

OUT = prepare.OUT / "ingest-routing"
CONTROLS = ("paragraph", "flat190", "near190", "near425", "flat85")


def inputs(cohort):
    if cohort == "mixed88":
        source = validated.DEST / "outcomes.json"
        rr = study.read(source)
        records = [
            dict(
                id=r["id"],
                doc=r["doc"],
                family=r["family"],
                panel=r["panel"],
                views={k.split("/")[0]: v for k, v in r["views"].items() if k.endswith("/900")},
            )
            for r in rr["rows"]
        ]
        files = [
            (d["document"], d["family"], score.DEV / "corpus" / d["document"], d["units"])
            for d in study.read(score.DEV / "neutral.json")
        ]
    else:
        if cohort == "fresh64":
            source = score.OUT / "pooled.json"
            files = [
                (r["document"], "qasper", prepare.OUT / p / "corpus" / r["document"], r["units"])
                for p in "AB"
                for r in study.read(prepare.OUT / p / "neutral.json")
            ]
        else:
            source = score.OUT / "historical-all-157.json"
            files = []
            for key in history.COHORTS:
                root, qs = history.materials(key)
                for r in qs:
                    name = r["paper"] + ".md"
                    files.append((name, "qasper", root / "corpus" / name, None))
        records = [
            dict(id=r["id"], doc=r["document"], family="qasper", panel=r["panel"], views=r["views"])
            for r in study.read(source)["rows"]
        ]
    return source, records, files


def choose(files):
    metadata = {}
    for name, group, path, units in files:
        raw = path.read_bytes()
        text = raw.decode()
        blocks = [text[a:b] for a, b in units] if units is not None else text.splitlines()
        attempts = []
        reader = None
        for _ in range(3):
            start = perf_counter()
            next_reader, m = block_rule.route(blocks)
            attempts.append(1000 * (perf_counter() - start))
            assert reader is None or reader == next_reader
            reader = next_reader
        assert name not in metadata
        metadata[name] = dict(
            family=group,
            route=reader,
            medianBlockTokens=m,
            blockCount=sum(bool(s.strip()) for s in blocks),
            firstMs=round(attempts[0], 3),
            repeatMedianMs=round(median(attempts[1:]), 3),
            sha256=study.qc.digest(raw),
        )
    return metadata


def run(cohort):
    plan = study.read(OUT / "plan.json")
    assert study.filehash(Path(block_rule.__file__)) == plan["method"]
    source, records, files = inputs(cohort)
    bydoc = choose(files)
    assert {r["doc"] for r in records} == set(bydoc)
    rows = []
    for r in records:
        arm = bydoc[r["doc"]]["route"]
        rows.append({**r, "views": {**r["views"], "routed": r["views"][arm]}})
    groups = sorted({r["family"] for r in rows})
    aggregate = {}
    pairs = {}
    for fam in groups:
        primary = validated.score.PRIMARY[fam] if cohort == "mixed88" else "highlight"
        keys = (primary,) if cohort == "mixed88" else (primary, "literal", "literalMulti")
        for p in ("all", "A", "B"):
            g = [r for r in rows if r["family"] == fam and p in ("all", r["panel"])]
            if not g:
                continue
            for m in keys:
                keyed = [r for r in g if r["views"]["routed"][m] is not None]
                if not keyed:
                    continue
                label = "/".join((fam, p, m))
                for a in ("routed", *CONTROLS):
                    v = [r["views"][a] for r in keyed]
                    aggregate[label + "/" + a] = dict(
                        n=len(v),
                        positive=sum(z[m] for z in v),
                        rate=round(mean(z[m] for z in v), 5),
                        meanTokens=round(mean(r["views"][a]["tokens"] for r in g), 2),
                        medianLocalMs=round(median(r["views"][a]["ms"] for r in g), 2),
                    )
                    if a == "routed":
                        continue
                    ds = [(r, r["views"]["routed"][m] - r["views"][a][m]) for r in keyed]
                    pairs[label + "/" + a] = dict(
                        questions=len(ds),
                        wins=sum(x > 0 for _, x in ds),
                        losses=sum(x < 0 for _, x in ds),
                        changePP=round(100 * mean(x for _, x in ds), 2),
                        **cluster(ds, "doc"),
                    )
    distribution = {fam: dict(Counter(v["route"] for v in bydoc.values() if v["family"] == fam)) for fam in groups}
    label = (
        "Exploratory on previously scored files"
        if cohort != "historical157"
        else (
            "Rule frozen before any paragraph scores on these files; "
            "documents previously used in other paper experiments"
        )
    )
    result = dict(
        cohort=cohort,
        interpretation=label,
        plan=study.filehash(OUT / "plan.json"),
        source=study.filehash(source),
        files=bydoc,
        distribution=distribution,
        metrics=aggregate,
        paired=pairs,
    )
    # Keep the first observed local timing for durable offline replay.
    saved = OUT / (cohort + ".json")
    if saved.exists():
        old = study.read(saved)
        for f, v in bydoc.items():
            for k in ("firstMs", "repeatMedianMs"):
                v[k] = old["files"][f][k]
    study.write_once(saved, result)
    md = [
        "# Ingestion-only block-size routing on " + cohort,
        label + ". The serving choice uses the median token count of the file’s original nonempty blocks. "
        "Below 47.5 it uses 190-token ordinary passages, above 380 it uses 190-token passages plus a "
        "neighbor, and in between it indexes original paragraphs. Each result reuses the identical "
        "900-token packet already served by that fixed method.",
        table(
            [
                "Family",
                "Files",
                "Flat 190 selected",
                "Paragraphs selected",
                "Neighbors selected",
                "Median initial routing ms/file",
            ],
            [
                [
                    f,
                    sum(distribution[f].values()),
                    distribution[f].get("flat190", 0),
                    distribution[f].get("paragraph", 0),
                    distribution[f].get("near190", 0),
                    round(median(v["firstMs"] for v in bydoc.values() if v["family"] == f), 2),
                ]
                for f in groups
            ],
        ),
        table(
            ["Family / endpoint", "Reader", "Score", "Eligible", "Mean source tokens", "Median local lookup ms"],
            [
                [
                    k.split("/")[0] + " / " + k.split("/")[2],
                    k.split("/")[-1],
                    v["rate"],
                    v["n"],
                    v["meanTokens"],
                    v["medianLocalMs"],
                ]
                for k, v in aggregate.items()
                if "/all/" in k
            ],
        ),
        table(
            ["Comparison", "Question gains / losses", "Change, pp", "95% source interval"],
            [
                [k, f"{v['wins']} / {v['losses']}", v["changePP"], v["pooled95PP"]]
                for k, v in pairs.items()
                if "/all/" in k
            ],
        ),
        "Choosing a method adds no query-time route call. Ingestion times include tokenizing each supplied block "
        "and computing its median, with model weights resident elsewhere; "
        "per-query times are from the original receipts. "
        "The three mixed-family endpoints cannot be combined as one accuracy measure.",
    ]
    (OUT / (cohort + ".md")).write_text("\n\n".join(md) + "\n")
    print(cohort, distribution, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cohort", choices=("mixed88", "fresh64", "historical157"))
    run(cli.parse_args().cohort)
