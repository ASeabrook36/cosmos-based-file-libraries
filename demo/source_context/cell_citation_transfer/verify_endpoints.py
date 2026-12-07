"""Identify the verified original observations for each printed change before collecting answers."""

import argparse
import json
from pathlib import Path

from verify_originals import DATES, DECLARATION, HERE, address, bounds, load, raw_sheet, sha

# Starting and ending observations, transcribed independently from the visible worksheet bands.
ENDPOINTS = {
    "K04C1": ("B10", "F10"),
    "K05C1": ("D17", "H17"),
    "K05C2": ("E17", "I17"),
    "S03C1": ("B13", "D13"),
    "S03C2": ("C13", "E13"),
    "S04C1": ("D20", "F20"),
    "H03C1": ("D12", "F12"),
    "H04C1": ("E29", "G29"),
}


def endpoint(ref, cells, spans, first, last, key):
    c, n = address(ref)
    path = []
    for r in range(first, last + 1):
        parents = [span for span in spans if (b := bounds(span))[0] <= c <= b[2] and b[1] <= r <= b[3]]
        assert len(parents) <= 1
        anchor = parents[0] if parents else f"{ref.rstrip('0123456789')}{r}"
        if not path or path[-1]["anchor"] != anchor:
            path.append({"anchor": anchor, "text": cells[anchor.split(":")[0]]})
    label = f"{key}{n}"
    return {
        "cell": ref,
        "value": cells[ref],
        "rowLabel": {"anchor": label, "text": cells[label]},
        "headers": path,
        "lines": sorted({n, *(bounds(p["anchor"])[1] for p in path)}),
    }


def qualify(folder):
    target_file = folder / "evaluation/physical-targets.json"
    specs = load(target_file)
    lookups = {c["id"]: (q, c) for q in specs["questions"].values() for c in q["claims"] if "cell" in c}
    claims = {}
    for cid, (begin, end) in ENDPOINTS.items():
        q, original = lookups[cid]
        path = folder / "originals" / q["workbook"]
        assert sha(path) == specs["sourceSHA256"][q["workbook"]]
        sheet, cells, spans = raw_sheet(path)
        assert sheet == q["sheet"]
        key, first, last = DECLARATION.search(cells["A1"]).groups()
        a, b = (endpoint(ref, cells, spans, int(first), int(last), key) for ref in (begin, end))
        assert a["rowLabel"] == b["rowLabel"] == original["rowLabel"]
        assert a["headers"][-1]["text"] == b["headers"][-1]["text"] == original["headers"][-1]["text"]

        def dates(item):
            return DATES.findall(" ".join(h["text"] for h in item["headers"]))

        assert len(dates(a)) == len(dates(b)) == 1
        assert dates(a) + dates(b) == dates(original)
        assert int(b["value"]) - int(a["value"]) == int(original["value"])
        claims[cid] = {k: q[k] for k in ("workbook", "document", "sheet")}
        claims[cid].update(
            {
                "changeCell": original["cell"],
                "changeValue": original["value"],
                "operation": "end minus start",
                "start": a,
                "end": b,
            }
        )
    assert {
        cid for cid, (q, c) in lookups.items() if len(DATES.findall(" ".join(h["text"] for h in c["headers"]))) == 2
    } == set(claims)
    return {"physicalTargetsSHA256": sha(target_file), "claims": claims}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--library", type=Path, default=HERE)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    proof = qualify(args.library)
    args.output.write_text(json.dumps(proof, indent=2, ensure_ascii=False) + "\n")
    print(len(proof["claims"]), "source-verified change derivations")
