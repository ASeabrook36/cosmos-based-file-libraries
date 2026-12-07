"""Rerender the unchanged authored-section reader under each ordinary reader's realized token spend."""

import argparse
import gzip
import hashlib
import json
from statistics import mean

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.select import OUT as PRIOR
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.paper_tree.nodes import Source, sections
from demo.library_transfer.paper_tree.pack import direct
from demo.library_transfer.paper_tree.score import interval
from demo.library_transfer.paper_tree.storage import CachedRows
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from .oracle import spans
from .ordinary import ARMS
from .selection import HERE, OUT


def seal():
    save(
        OUT / "matched-cost-lock.json",
        dict(
            ordinary=sha(OUT / "ordinary-control-lock.json"),
            implementation=sha(HERE / "matched_cost.py"),
            rule=(
                "Give authored sections the original ordinary reader’s realized token budget. "
                "Reproduce every full-budget packet and preserve all original source annotations."
            ),
        ),
    )


def complete(intervals, proofs, text):
    merged = []
    for a, b in sorted(intervals):
        if merged and (a <= merged[-1][1] or text[merged[-1][1] : a].isspace()):
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return any(
        all(any(all(any(x <= a and b <= y for x, y in merged) for a, b in chain) for chain in opts) for opts in ana)
        for ana in proofs
    )


def run(label):
    seal()
    original = label == "previous"
    root = PRIOR if original else OUT / "inputs" / label
    qset = json.loads((root / "selection.json").read_text())
    qs = qset["questions"] if original else qset
    gold = json.loads((root / "crossline-source-key.json").read_text())
    if original:
        ordinary = {r["id"]: r["arms"] for r in json.loads((root / "crossline-scores.json").read_text())}
    else:
        ordinary = {r["id"]: r["views"] for r in json.loads((OUT / "ordinary" / (label + "-results.json")).read_text())}
    scorepath = (root / "hierarchy" / "scores.json") if original else (OUT / "results" / label / "source-scores.json")
    verified = {r["id"]: r["results"] for r in json.loads(scorepath.read_text())}
    cached = CachedRows()
    all_rows = []
    with DenseEncoder(CACHE) as enc:
        for q in qs:
            uid = q["id"]
            doc = q["paper"] + ".md"
            f = root / "corpus" / doc
            src = Source(f.read_text().removesuffix("\n"))
            proofs = spans(gold[uid], src)
            if not proofs:
                continue
            receipt = (root / "hierarchy" / "receipts" if original else OUT / "packets" / label) / (uid + ".json.gz")
            raw = json.loads(gzip.decompress(receipt.read_bytes()))
            leaves = src.windows(190, 20)
            units, _ = sections(src)
            vector = enc.encode([q["question"]], cache=False)[0]

            def rank(nodes, src=src, q=q, vector=vector):
                idx = Hybrid([src.text[n.lo : n.hi] for n in nodes], cached)
                order = np.argsort(-idx.scores(q["question"], vector), kind="stable")
                idx.db.close()
                return order

            loc = [leaves[i] for i in rank(leaves)]
            order = rank(units)
            for cap in (900,) if original else (900, 5500):
                prev = direct(src, doc, cap, units, order, loc, False)
                v = raw["views"][f"authorSection/{cap}"]
                assert hashlib.sha256("\n\n".join(prev.parts).encode()).hexdigest() == v["sha256"]
                assert complete(prev.spans, proofs, src.text) == verified[uid][f"authorSection/{cap}"]["highlights"]
                for a in ARMS:
                    base = ordinary[uid][a if original else f"{a}/{cap}"]
                    qcap = base["tokens"]
                    p = direct(src, doc, qcap, units, order, loc, False)
                    assert 0 <= p.used <= qcap <= cap
                    all_rows.append(
                        dict(
                            id=uid,
                            panel=label,
                            cap=cap,
                            arm=a,
                            ordinary=base["highlights"],
                            section=complete(p.spans, proofs, src.text),
                            fixedCapSection=complete(prev.spans, proofs, src.text),
                            ordinaryTokens=qcap,
                            sectionTokens=p.used,
                        )
                    )
    cached.db.close()
    dest = OUT / "matched-cost"
    save(dest / (label + ".json"), all_rows)
    return all_rows


def report():
    folder = OUT / "matched-cost"
    groups = {p.stem: json.loads(p.read_text()) for p in folder.glob("*.json")}
    if "A" in groups and "B" in groups:
        groups["fresh combined"] = groups["A"] + groups["B"]
    summary = []
    for label, group in groups.items():
        for cap in (900, 5500):
            for a in ARMS:
                g = [x for x in group if x["cap"] == cap and x["arm"] == a]
                if not g:
                    continue
                d = [int(x["section"]) - int(x["ordinary"]) for x in g]
                summary.append(
                    [
                        label,
                        cap,
                        a,
                        len(g),
                        sum(x["section"] for x in g),
                        sum(x["ordinary"] for x in g),
                        f"{d.count(1)} / {d.count(-1)}",
                        f"{round(100 * mean(d), 2)} {interval(d)}",
                        round(mean(x["sectionTokens"] for x in g), 1),
                        round(mean(x["ordinaryTokens"] for x in g), 1),
                    ]
                )
    md = [
        "# Direct authored search at every ordinary reader’s actual spend",
        "The candidate has the exact number of display tokens the ordinary reader used for that "
        "question. Source, headers and citation markers all count. "
        "The ordinary readers and original full-allowance authored displays are unchanged. All "
        "previously published full-budget authored packets replayed identically.",
        table(
            [
                "Panel",
                "Max budget",
                "Ordinary arm",
                "N",
                "Section proofs",
                "Ordinary proofs",
                "Wins / losses",
                "Net pp [95%]",
                "Mean section tokens",
                "Mean ordinary tokens",
            ],
            summary,
        ),
    ]
    (folder / "readout.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("previous", "A", "B", "seal", "report"))
    a = p.parse_args()
    if a.action == "seal":
        seal()
    elif a.action == "report":
        report()
    else:
        run(a.action)
        report()
