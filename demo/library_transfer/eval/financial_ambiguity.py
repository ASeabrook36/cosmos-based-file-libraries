"""Flag identical metric labels with competing real changes before consulting native grades."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numeric_table_opportunity as numeric
import study

from demo.library_transfer.analysis import paired

OUT = study.root_for("native-financial-rows")


def identify():
    design, _ = study.verify_seal(OUT)
    picks = study.read(study.ROOT / design["fixture"] / "sample.json")["rows"]
    a = study.read(study.root_for("numeric-table-opportunity") / "source-opportunity.json")["questions"]
    b = study.read(study.root_for("typed-table-percent") / "coordinate-oracle.json")["questions"]
    key = {q["id"]: q for q in a + b}
    raw = Path("/private/tmp/library-public-bench/tatqa.json")
    assert study.filehash(raw) == numeric.SOURCE_SHA
    src = {s["table"]["uid"]: s for s in json.loads(raw.read_bytes())}
    flags = []
    for p in picks:
        q = key[p["id"]]
        g, _, _ = numeric.source_grid(src[p["upstream"]]["table"]["table"])
        (r, c), (s, d) = q["zeroBasedSourceCells"]
        if r != s:
            continue
        for i, row in enumerate(g):
            if i == r or len(row) <= max(c, d) or row[0].casefold() != g[r][0].casefold():
                continue
            m, n = numeric.amount(row[c]), numeric.amount(row[d])
            if m is not None and n is not None and m - n != numeric.amount(g[r][c]) - numeric.amount(g[r][d]):
                flags.append(
                    dict(
                        id=q["id"],
                        question=q["question"],
                        document=p["document"],
                        rowLabel=row[0],
                        officialR=r + 1,
                        otherR=i + 1,
                        officialPair=[g[r][c], g[r][d]],
                        alternative=[row[c], row[d]],
                    )
                )
    assert len(flags) == 1 and flags[0]["id"] == "acbacb07-2a66-418b-b6da-53424c35abd5"
    out = OUT / "ambiguous-source.json"
    if not out.exists():
        assert not (OUT / "reviews.json").exists()
    study.write_once(
        out,
        dict(
            freezeSHA256=study.filehash(OUT / "freeze.json"),
            sourceSHA256=numeric.SOURCE_SHA,
            codeSHA256=study.filehash(Path(__file__)),
            flags=flags,
            assessment="The question asks for Other receivables. Current and non-current sections have the same "
            "row label and values for both years. The question omits the choice of section. "
            "Retain it in the registered primary result and separately omit this one question as a sensitivity.",
            scope="Exact duplicate row-label scan on the 24 sampled tables. Other ambiguities may exist.",
        ),
    )
    return {f["id"] for f in flags}


def sensitivity():
    flags = identify()
    d, qs = study.verify_seal(OUT)
    meta = {q["id"]: q["document"] for q in study.read(study.ROOT / d["fixture"] / "sample.json")["rows"]}
    matches = defaultdict(dict)
    for v in study.read(OUT / "reviews.json")["rows"]:
        if v["id"] not in flags:
            matches[v["tier"], v["id"]][v["arm"]] = {**v, "genre": qs[v["id"]]["genre"]}
    metrics = {a: sum(r[a]["supported"] for r in matches.values()) for a in d["arms"]}
    cs = {b: paired(matches, b, "ranked_rows160", meta) for b in ["table_first160", "table_first900"]}
    study.write_once(OUT / "ambiguity-sensitivity.json", dict(n=len(matches), fullySupported=metrics, paired=cs))
    print(len(matches), metrics)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["identify", "sensitivity"])
    if p.parse_args().action == "identify":
        print(identify())
    else:
        sensitivity()
