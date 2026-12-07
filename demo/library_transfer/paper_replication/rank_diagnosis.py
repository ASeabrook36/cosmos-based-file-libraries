"""Locate the first affordable self-sufficient source unit in the unchanged actual hybrid ranking."""

import json

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.paper_tree.nodes import Source, sections, shuffled
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.paper_tree.storage import CachedRows
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from .controls import shifted
from .oracle import spans, supports
from .selection import OUT


def diagnose():
    cached = CachedRows()
    output = []
    valid = {r["id"] for r in json.loads((OUT / "source-audit" / "reviews.json").read_text()) if r["status"] == "valid"}
    with DenseEncoder(CACHE) as enc:
        for label in "AB":
            root = OUT / "inputs" / label
            qs = json.loads((root / "selection.json").read_text())
            gold = json.loads((root / "crossline-source-key.json").read_text())
            raws = {r["id"]: r for r in json.loads((OUT / "results" / label / "source-scores.json").read_text())}
            for q in qs:
                doc = q["paper"] + ".md"
                src = Source((root / "corpus" / doc).read_text().removesuffix("\n"))
                uid = q["id"]
                proof = spans(gold[uid], src)
                render = Packet(src, doc, 5500)
                bl, levels = sections(src)
                fake, _ = shuffled(bl)
                joined, _ = shifted(src)
                vec = enc.encode([q["question"]], cache=False)[0]
                arms = dict(
                    authorSection=bl,
                    authorAllLevels=levels,
                    matchedSection=fake,
                    paragraphMatchedSection=joined["paragraphMatchedSection"],
                    fixed500=src.windows(500, 50),
                    fixed5000=src.windows(5000, 500),
                    leafOnly=src.windows(190, 20),
                )
                for arm, ns in arms.items():
                    ix = Hybrid([src.text[n.lo : n.hi] for n in ns], cached)
                    rank = np.argsort(-ix.scores(q["question"], vec), kind="stable")
                    ix.db.close()
                    for cap in (900, 5500):
                        affordable = [
                            i + 1
                            for i, j in enumerate(rank)
                            if ns[j].lo < ns[j].hi
                            and supports(ns[j], proof)
                            and tokens(render.card(ns[j].lo, ns[j].hi)) <= cap
                        ]
                        first = min(affordable, default=None)
                        observed = raws[uid]["results"][f"{arm}/{cap}"]["highlights"]
                        output.append(
                            dict(
                                panel=label,
                                id=uid,
                                arm=arm,
                                cap=cap,
                                sourceAuditValid=uid in valid,
                                rank=first,
                                eligibleUnits=len(affordable),
                                totalUnits=len(ns),
                                observedComplete=observed,
                            )
                        )
    cached.db.close()
    save(OUT / "results" / "rank-diagnosis.json", output)
    md = [
        "# Is a whole proof available before search, and where does it rank?",
        "A qualifying unit must include the full original human proof and fit the entire display allowance by itself. "
        "Results use the original full-text lexical and dense fusion, with the same source and frozen "
        "question. The final packet can also assemble a complete proof from pieces. The last column counts such "
        "successes when no single affordable indexed unit could do it. This diagnostic uses "
        "the source key after ranking.",
        table(
            [
                "Source set",
                "Cap",
                "Index",
                "N",
                "Any affordable complete unit",
                "Rank 1",
                "Top 3",
                "Top 5",
                "Top 10",
                "Packed complete",
                "Packed despite no such unit",
            ],
            [
                [
                    label,
                    cap,
                    arm,
                    len(g),
                    sum(z["rank"] is not None for z in g),
                    *[sum(z["rank"] is not None and z["rank"] <= k for z in g) for k in (1, 3, 5, 10)],
                    sum(z["observedComplete"] for z in g),
                    sum(z["observedComplete"] and z["rank"] is None for z in g),
                ]
                for label, rs in [("all", output), ("audited valid", [r for r in output if r["sourceAuditValid"]])]
                for cap in (900, 5500)
                for arm in dict.fromkeys(r["arm"] for r in rs)
                for g in [[z for z in rs if z["arm"] == arm and z["cap"] == cap]]
            ],
        ),
    ]
    (OUT / "results" / "rank-diagnosis.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    diagnose()
