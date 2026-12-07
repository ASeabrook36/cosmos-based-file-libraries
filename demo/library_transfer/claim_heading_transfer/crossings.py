"""Measure section changes inside a first passage that visibly acquired a heading prefix."""

import bisect
from collections import Counter, defaultdict

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.claim_transfer import material
from demo.library_transfer.eval import study

from .run import OUT


def run():
    counts = defaultdict(Counter)
    cases = []
    for panel in material.PANELS:
        bydoc = {p["document"]: p for p in search.load(material.OUT / panel / "sources.json.gz")}
        heads = {p["document"]: p["paths"] for p in search.load(OUT / panel / "heading-map.json.gz")}
        for mode in ("library", "supplied"):
            root = OUT / panel / mode
            seal = study.read(root / "rank-lock.json")
            for f, h in seal["packets"].items():
                assert study.filehash(root / f) == h
                row = search.load(root / f)
                for key, new in row["cases"].items():
                    if not key.endswith("/path"):
                        continue
                    base, cap, _ = key.split("/")
                    old = row["cases"][f"{base}/{cap}/original"]
                    d, a, b = old["blocks"][0][0]
                    starts = [s for s, _ in heads[d]]
                    t = bydoc[d]["text"]
                    first = a
                    while first < b and t[first].isspace():
                        first += 1
                    idx = bisect.bisect_right(starts, first) - 1
                    if idx < 0:
                        continue
                    path = heads[d][idx][1]
                    shown = [(lo, hi) for doc, lo, hi in new["blocks"][0] if doc == d]
                    gains = [(lo, hi) for lo, hi in path if (lo, hi) in shown and hi <= first]
                    if not gains:
                        continue
                    # New section onset within the original first passage, still present in the emitted block.
                    transitions = [s for s in starts if first < s < b and any(lo <= s < hi for lo, hi in shown)]
                    group = "mixed" if panel != "Public40" else "named"
                    dest = counts[(mode, group, base, cap)]
                    dest["activatedFirst"] += 1
                    dest["crossed"] += int(bool(transitions))
                    cases.append(
                        dict(
                            panel=panel,
                            id=row["id"],
                            scope=mode,
                            base=base,
                            cap=cap,
                            document=d,
                            first=[a, b],
                            gained=gains,
                            retainedSectionChanges=transitions,
                        )
                    )
    study.write_once(
        OUT / "first-passage-crossings.json", dict(groups={"/".join(k): v for k, v in counts.items()}, cases=cases)
    )


if __name__ == "__main__":
    run()
