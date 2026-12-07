"""Audit which official source ranges a single authored field window could cover after the actual hit."""

import gzip
import json
from collections import Counter

from demo.library_transfer.eval import study, techqa_sections, techqa_source
from demo.library_transfer.eval import techqa_field_pairs as fields
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens


def run():
    outcomes = study.read(fields.OUT / "results.json")
    history = {s["id"]: s for s in outcomes["rows"]}
    rows = []
    for panel in "AB":
        d = techqa_source.OUT / panel
        meta = study.read(d / "files.json")
        keys = {r["id"]: r for r in study.read(d / "proof.json")}
        views = json.loads(gzip.decompress((fields.OUT / panel / "openings.json.gz").read_bytes()))
        for view in views:
            i = view["id"]
            r = history[i]
            if not r["activated"]:
                continue
            hit = reader.Span(*view["firstHit"])
            tar = reader.Span(*view["linkedTarget"][:3])
            src = reader.Source(hit.doc, (d / "corpus" / hit.doc).read_bytes().decode())
            gold = keys[i]
            assert hit.doc == tar.doc
            matches = []
            if hit.doc == gold["document"]:
                for window in src.windows(tar, 125):
                    candidates = [hit, *reader.gaps(window, [(hit.lo, hit.hi)])]
                    cost = tokens("\n\n".join(src.card(s) for s in candidates))
                    exact = techqa_sections.assess(gold["witness"], [(s.lo, s.hi) for s in candidates])[0]
                    if exact and cost <= 300:
                        matches.append(dict(span=[window.lo, window.hi], visibleTokens=cost))
            other = None
            if hit.doc != gold["document"]:
                other = "wrong-note"
            elif not r["destinationContainsMark"]:
                other = "selected-field-excludes-some-official-evidence"
            elif r["hitAndMinimalMarkedCardTokens"] > 300:
                other = "original-hit-plus-entire-witness-exceeds-budget"
            elif not matches:
                other = "no-one-125-window-plus-hit-covers-the-complete-mark"
            elif not r["outcomes"]["pair"]["complete"]:
                other = "suitable-field-window-exists-but-retrieved-packet-misses"
            else:
                other = "complete"
            rows.append(
                dict(
                    panel=panel,
                    id=i,
                    sourceTitle=meta[hit.doc]["title"],
                    cause=other,
                    passWithPublishedKey=r["outcomes"]["pair"]["complete"],
                    ordinaryNeighborComplete=r["outcomes"]["near125"]["complete"],
                    withSelectedDestinationAndAnOracleWindow=bool(matches),
                    windows=matches,
                )
            )
    out = dict(
        method=(
            "After freezing every real query packet, use the official marked source interval only for diagnosis. "
            "Test every original 125-token window of the actual selected destination plus the complete top passage "
            "under the same 300-token cap. No changes to the reader or source scores. Cases can pass by subsequent "
            "ordinary fallback even if their selected destination excludes the official mark."
        ),
        linkedSourceSHA256=study.filehash(fields.OUT / "results.json"),
        summary=[
            dict(
                panel=p,
                activated=len(subset),
                oracleOneWindow=sum(s["withSelectedDestinationAndAnOracleWindow"] for s in subset),
                categories=dict(Counter(s["cause"] for s in subset)),
            )
            for p in ("A", "B", "all")
            if (subset := [s for s in rows if p == "all" or p == s["panel"]])
        ],
        rows=rows,
    )
    study.write_once(fields.OUT / "window-ceiling.json", out)
    print(out["summary"])


if __name__ == "__main__":
    run()
