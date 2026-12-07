"""Count first whole selections, anchored excerpts and exact support before later results are added."""

import gzip
import json
from statistics import mean, median

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.engine import tokens

from .matched_cost import complete
from .oracle import spans
from .selection import OUT


def report():
    headers = [
        "Panel",
        "Reader",
        "Cap",
        "N",
        "First whole",
        "First crop",
        "First node held full proof",
        "Complete after packing",
        "Median original first-node tokens",
        "Mean cards",
        "Mean display tokens",
    ]
    output = []
    events = []
    for label in ("A", "B"):
        if not (OUT / "results" / label / "source-scores.json").exists():
            continue
        root = OUT / "inputs" / label
        gold = json.loads((root / "crossline-source-key.json").read_text())
        qs = json.loads((root / "selection.json").read_text())
        for q in qs:
            uid = q["id"]
            raw = json.loads(gzip.decompress((OUT / "packets" / label / (uid + ".json.gz")).read_bytes()))
            src = Source((root / "corpus" / raw["doc"]).read_text().removesuffix("\n"))
            proof = spans(gold[uid], src)
            for name in (
                "authorSection",
                "authorAllLevels",
                "matchedSection",
                "paragraphMatchedSection",
                "fixed500",
                "fixed5000",
                "leafOnly",
                "authorTree",
            ):
                for cap in (900, 5500):
                    view = raw["views"][f"{name}/{cap}"]
                    first = view["trace"][0]
                    lo, hi = first["node"]
                    events.append(
                        dict(
                            panel=label,
                            id=uid,
                            arm=name,
                            cap=cap,
                            whole=first["kind"] == "whole",
                            size=tokens(src.text[lo:hi]),
                            firstProof=complete(first["added"], proof, src.text),
                            packetProof=complete(view["ranges"], proof, src.text),
                            cards=len(view["ranges"]),
                            tokens=view["tokens"],
                        )
                    )
    if not events:
        return
    groups = {w: [r for r in events if r["panel"] == w] for w in sorted({r["panel"] for r in events})}
    if len(groups) == 2:
        groups["both"] = events
    for lab, rs in groups.items():
        for cap in (900, 5500):
            for arm in dict.fromkeys(r["arm"] for r in rs):
                g = [r for r in rs if r["arm"] == arm and r["cap"] == cap]
                n = len(g)
                full = sum(r["whole"] for r in g)
                output.append(
                    [
                        lab,
                        arm,
                        cap,
                        n,
                        full,
                        n - full,
                        sum(r["firstProof"] for r in g),
                        sum(r["packetProof"] for r in g),
                        round(median(r["size"] for r in g)),
                        round(mean(r["cards"] for r in g), 1),
                        round(mean(r["tokens"] for r in g), 1),
                    ]
                )
    dest = OUT / "results"
    save(dest / ("operations-" + "-".join(k for k in groups if k != "both") + ".json"), events)
    (dest / "operations.md").write_text(
        "# What did the reader actually open?\n\n"
        "The serving policy ranks units and chooses a full unit if it fits the remaining budget. A large direct hit "
        "is clipped around the best small locator inside it. The source-first measure asks if the very first displayed "
        "unit alone contains the complete original human proof. More units can later fill missing evidence. These are "
        "deterministic service choices. The separate answer models see the resulting original excerpts.\n\n"
        + table(headers, output)
        + "\n"
    )


if __name__ == "__main__":
    report()
