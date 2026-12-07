"""Apply all previously verified alternative proofs to the saved representation and display-budget comparisons."""

import argparse
import bisect
import gzip
import json
from collections import defaultdict

from demo.library_transfer.display_budget import standalone
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage


def boundary_packet(ev, names, ranges):
    sources = []
    for index, a, b in ranges:
        doc = names[index]
        starts = ev.starts[doc]
        first = bisect.bisect_right(starts, a) - 1
        last = bisect.bisect_right(starts, b - 1) - 1
        lines = ev.documents[doc][0]
        for i in range(first, last + 1):
            lo = max(0, a - starts[i])
            hi = min(len(lines[i]), b - starts[i])
            if hi > lo:
                sources.append(
                    dict(
                        document=doc, start_line=i + 1, end_line=i + 1, start_char=lo, end_char=hi, text=lines[i][lo:hi]
                    )
                )
    return {"text": "\n".join(s["text"] for s in sources), "sources": sources}


def report(panel, mode):
    ev = ProofCoverage({"primary": "Primary", "u1": "U1", "u2": "U2"}[panel])
    stage = "primary" if panel == "primary" else panel + "-base"
    root = study.RECORDS / mode / (panel if mode == "source-boundaries" else stage)
    source = study.read(root / "outcomes.json")
    counts = defaultdict(lambda: [0, 0])
    decisions = []
    if mode == "source-boundaries":
        [blob] = list(root.glob("*.json.gz"))
        data = json.loads(gzip.decompress(blob.read_bytes()))
        names = sorted(ev.documents)
        for q, variants in data["rows"].items():
            for key, v in variants.items():
                val = ev.score(q, boundary_packet(ev, names, v["ranges"]))
                decisions.append([q, key, val])
    else:
        for q in ev.questions:
            variants = json.loads(gzip.decompress((root / (q + ".json.gz")).read_bytes()))
            for arm in standalone.ARMS:
                for display in ("original", "compact"):
                    for cap in standalone.LIMITS:
                        eligible = [k for k in standalone.SOURCE if variants[f"{arm}/{k}"][display] <= cap]
                        spans = variants[f"{arm}/{max(eligible)}"]["sources"] if eligible else []
                        val = ev.score(q, {"sources": spans, "text": "\n".join(s["text"] for s in spans)})
                        decisions.append([q, f"{arm}/{display}/{cap}", val])
    for _, key, val in decisions:
        if val is not None:
            counts[key][0] += int(val)
            counts[key][1] += 1
    assert all(n == len(ev.proofs) for _, n in counts.values())
    study.write_once(
        root / "all-verified-proofs.json",
        {
            "originalScoreSHA256": study.filehash(root / "outcomes.json"),
            "questionsWithVerifiedProof": len(ev.proofs),
            "scoreCounts": dict(counts),
            "originalRestrictedScoreFields": list(source),
            "rows": sorted(decisions),
        },
    )
    print(panel, mode, len(ev.proofs), "scorable", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["source-boundaries", "display-budget"])
    parser.add_argument("panel", choices=["primary", "u1", "u2"])
    args = parser.parse_args()
    report(args.panel, args.mode)
