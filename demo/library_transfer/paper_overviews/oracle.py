"""Source-only attainable packet bound from complete human-selected text, counting citation tokens."""

import itertools
import json
from collections import Counter, defaultdict

from demo.library_transfer.reader.engine import tokens

from .freeze import save
from .select import OUT


def cost(chain, lines, doc):
    grouped = defaultdict(list)
    for n, a, b in chain:
        grouped[n].append((a, b))
    pieces = []
    for n, intervals in sorted(grouped.items()):
        merged = []
        for a, b in sorted(intervals):
            if merged and (a <= merged[-1][1] or lines[n - 1][merged[-1][1] : a].isspace()):
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        for a, b in merged:
            pieces.append((n, a, b))
    # Adjacent line fragments can share a range citation if they touch the boundary.
    runs = []
    for n, a, b in pieces:
        if runs and n == runs[-1][-1][0] + 1 and a == 0 and runs[-1][-1][2] == len(lines[n - 2]):
            runs[-1].append((n, a, b))
        else:
            runs.append([(n, a, b)])
    cards = []
    for run in runs:
        text = "\n".join(lines[n - 1][a:b] for n, a, b in run)
        cards.append(f"[{doc}:L{run[0][0]}-L{run[-1][0]}]\n{text}")
    return tokens("\n\n".join(cards))


def main():
    keys = json.loads((OUT / "crossline-source-key.json").read_text())
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    geometry = {r["id"]: r for r in json.loads((OUT / "crossline-geometry.json").read_text())}
    out = []
    for q in rows:
        doc = q["paper"] + ".md"
        lines = (OUT / "corpus" / doc).read_text().splitlines()
        candidates = []
        for ann in keys[q["id"]]:
            if ann["eligible"]["highlights"]:
                for choices in itertools.product(*ann["chains"]):
                    candidates.append(cost([part for chain in choices for part in chain], lines, doc))
        out.append(
            dict(
                id=q["id"],
                category=q["category"],
                band=geometry[q["id"]]["band"],
                exactOraclePacketTokens=min(candidates, default=None),
            )
        )
    save(OUT / "oracle-cost.json", out)
    known = [r for r in out if r["exactOraclePacketTokens"] is not None]
    print(
        len(known), "of", len(out), "text scorable", sum(r["exactOraclePacketTokens"] <= 900 for r in known), "can fit"
    )
    print(Counter(r["band"] for r in known if r["exactOraclePacketTokens"] > 900))


if __name__ == "__main__":
    main()
