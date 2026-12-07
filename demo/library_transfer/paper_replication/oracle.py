"""How often a complete human proof can fit in any one indexed unit before a ranking decision."""

import json
from statistics import median

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.select import OUT as PRIOR
from demo.library_transfer.paper_tree.nodes import Source, sections, shuffled
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from .controls import shifted
from .selection import HERE, OUT


def spans(anns, src):
    out = []
    for a in anns:
        if not a["eligible"]["highlights"]:
            continue
        out.append(
            [
                [[(src.lines[n - 1] + lo, src.lines[n - 1] + hi) for n, lo, hi in chain] for chain in opts]
                for opts in a["chains"]
            ]
        )
    return out


def supports(node, chains):
    return any(
        all(any(all(node.lo <= a and b <= node.hi for a, b in chain) for chain in group) for group in ann)
        for ann in chains
    )


def run():
    folders = {"previous 85": PRIOR, "A": OUT / "inputs" / "A", "B": OUT / "inputs" / "B"}
    save(OUT / "oracle-lock.json", dict(primary=sha(OUT / "retrieval-lock.json"), rule=sha(HERE / "oracle.py")))
    data = []
    for panel, root in folders.items():
        qs = json.loads((root / "selection.json").read_text())
        qs = qs["questions"] if isinstance(qs, dict) else qs
        keys = json.loads((root / "crossline-source-key.json").read_text())
        for q in qs:
            uid = q["id"]
            doc = q["paper"] + ".md"
            src = Source((root / "corpus" / doc).read_text().removesuffix("\n"))
            renderer = Packet(src, doc, 5500)
            chains = spans(keys[uid], src)
            bl, levels = sections(src)
            fake, _ = shuffled(bl)
            controls, empty = shifted(src)
            arms = {
                "fixed500": src.windows(500, 50),
                "fixed5000": src.windows(5000, 500),
                "leafOnly": src.windows(190, 20),
                "authorSection": bl,
                "authorAllLevels": levels,
                "matchedSection": fake,
                **controls,
            }
            row = {}
            for arm, ns in arms.items():
                costs = [tokens(renderer.card(n.lo, n.hi)) for n in ns if n.hi > n.lo and supports(n, chains)]
                row[arm] = dict(
                    minimumWholeNode=min(costs, default=None),
                    anyValidNode=bool(costs),
                    rows=len(ns),
                    at900=any(x <= 900 for x in costs),
                    at5500=any(x <= 5500 for x in costs),
                )
            data.append(dict(panel=panel, id=uid, eligible=bool(chains), emptyParagraphRows=empty, arms=row))
    save(OUT / "single-node-oracle.json", data)
    groups = {g: [r for r in data if r["panel"] == g and r["eligible"]] for g in folders}
    groups["fresh A+B"] = groups["A"] + groups["B"]
    md = [
        "# When can one entire node carry the human evidence?",
        "This calculation has perfect knowledge of the original publisher highlights and no query ranking. It asks "
        "whether any single complete indexed unit, including one citation, can contain the entire literal human proof "
        "within the allowance. Practical readers can combine multiple units, so this is a single-unit opportunity, "
        "rather than a ceiling on the complete reader.",
        table(
            [
                "Panel",
                "Representation",
                "Cases",
                "Any complete node at 900",
                "Any at 5,500",
                "Any size",
                "Median cheapest valid whole node",
            ],
            [
                [
                    lab,
                    a,
                    len(g),
                    sum(r["arms"][a]["at900"] for r in g),
                    sum(r["arms"][a]["at5500"] for r in g),
                    sum(r["arms"][a]["anyValidNode"] for r in g),
                    median(v) if v else "—",
                ]
                for lab, g in groups.items()
                for a in data[0]["arms"]
                for v in [[r["arms"][a]["minimumWholeNode"] for r in g if r["arms"][a]["minimumWholeNode"] is not None]]
            ],
        ),
    ]
    (OUT / "single-node-oracle.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    run()
