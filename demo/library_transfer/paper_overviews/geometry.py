"""Smallest contiguous passage containing a complete original human highlight path. Source only."""

import json
from collections import Counter

from demo.library_transfer.reader.engine import tokens

from .freeze import save, sha
from .select import OUT


def geometry(annotations, lines):
    full = "\n".join(lines)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    best = None
    for ann in annotations:
        if not ann["eligible"]["highlights"]:
            continue
        choices = [[(offsets[n - 1] + a, offsets[n - 1] + b) for n, a, b in opt] for opt in ann["highlights"]]
        # At an optimal start at least one selected source interval must begin there.
        for start in {a for opts in choices for a, b in opts}:
            ends = [min((b for a, b in opts if a >= start), default=None) for opts in choices]
            if None in ends:
                continue
            span = full[start : max(ends)]
            width = tokens(span)
            if best is None or width < best:
                best = width
    return best


def main():
    gold = json.loads((OUT / "gold.json").read_text())
    assert json.loads((OUT / "freeze.json").read_text())["gold"] == sha(OUT / "gold.json")
    rows = {r["id"]: r for r in json.loads((OUT / "selection.json").read_text())["questions"]}
    out = []
    for g in gold:
        lines = (OUT / "corpus" / g["document"]).read_text().splitlines()
        width = geometry(g["annotations"], lines)
        bucket = next(
            (f"≤{n}" for n in (190, 425, 900) if width is not None and width <= n),
            "dispersed" if width else "unavailable",
        )
        out.append(
            dict(
                id=g["id"],
                category=rows[g["id"]]["category"],
                split=rows[g["id"]]["split"],
                sourceTokens=tokens("\n".join(lines)),
                minimumContiguousTokens=width,
                bucket=bucket,
            )
        )
    save(OUT / "source-geometry.json", out)
    print(Counter(r["bucket"] for r in out))


if __name__ == "__main__":
    main()
