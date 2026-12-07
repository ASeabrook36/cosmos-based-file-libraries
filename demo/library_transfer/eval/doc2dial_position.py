"""Check the start of the first-ranked page as a control on first-turn government questions."""

import gzip
import json
from collections import defaultdict

from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens


def prefix(source, cap):
    lo, hi = 0, len(source.text)
    while lo < hi:
        m = (lo + hi + 1) // 2
        if tokens(source.card(reader.Span(source.name, 0, m))) <= cap:
            lo = m
        else:
            hi = m - 1
    return lo


def main():
    results = []
    grouped = defaultdict(list)
    for panel in ("A", "B"):
        dest = trial.OUT / panel
        docs = {k: reader.Source(k, (dest / "corpus" / k).read_text()) for k in study.read(dest / "files.json")}
        base = json.loads(gzip.decompress((dest / "openings.json.gz").read_bytes()))
        short = study.read(dest / "short-controls.json")["rows"]
        proofs = {r["id"]: r for r in study.read(dest / "proof.json")}
        before = {k: prefix(d, 300) for k, d in docs.items()}
        for r in base + short:
            if r["scope"] != "library" or r["cap"] != 300:
                continue
            p = proofs[r["id"]]
            origin = p["document"]
            name = r["ranges"][0][0]
            shown = [(a, b) for k, a, b in r["ranges"] if k == origin]
            row = dict(
                id=r["id"],
                panel=panel,
                arm=r["arm"],
                firstFileCorrect=origin == name,
                ownPacket=trial.contains(p["solution"], shown),
                first300OfSameFirstFile=trial.contains(p["solution"], [(0, before[name])] if origin == name else []),
                first300OfKnownFile=trial.contains(p["solution"], [(0, before[origin])]),
            )
            grouped[r["arm"]].append(row)
            results.append(row)
    keys = ("firstFileCorrect", "ownPacket", "first300OfSameFirstFile", "first300OfKnownFile")
    summary = {arm: {k: sum(z[k] for z in rs) for k in keys} for arm, rs in grouped.items()}
    study.write_once(
        trial.OUT / "position-check.json",
        dict(
            method="Offline mechanism check. After the original top file has been selected, return its actual opening "
            "up to the same 300 tokens including its line citation. The known-file figure is a diagnostic oracle.",
            rows=results,
            summary=summary,
        ),
    )
    print(summary)


if __name__ == "__main__":
    main()
