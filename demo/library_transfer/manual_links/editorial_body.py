"""Check whether expending room on cross-references displaces the editor's direct FAQ answer."""

import argparse
from pathlib import Path
from statistics import mean

from demo.library_transfer.eval import study as artifacts

from . import study
from .reader import contains, visible_ranges


def retained_lines(manual, item):
    doc = item["doc"]
    linked = {n for e in manual.edges[doc] for n in range(e.start, e.end + 1)}
    headings = {n for n, _ in manual.heads[doc]}
    return [
        n
        for n in range(item["line"] + 1, item["last"] + 1)
        if n not in linked and n not in headings and study.substantive(manual.lines[doc][n - 1])
    ]


def run(seal=False):
    out = study.OUT
    manifest = out / "direct-answer-sensitivity-design.json"
    if not manifest.is_file():
        assert not (out / "packets.json").exists()
    m = study.Manual(study.ROOT)
    _, gold = study.cohort(m)
    selected = {q: retained_lines(m, val) for q, val in gold.items()}
    artifacts.write_once(
        manifest,
        {
            "readerDesignSHA256": artifacts.filehash(out / "design.json"),
            "evaluatorSHA256": artifacts.filehash(Path(__file__)),
            "scope": "Prospective sensitivity frozen while dense indexing ran, before any packet was produced. "
            "Check every substantive direct source line in the original FAQ answer, omitting headings and lines "
            "occupied by resolvable cross-file references. Count entire qualifying lines exactly within verified "
            "original character spans. Each question gets equal weight. These are text-retention measures, "
            "which do not establish whether each line is essential for a factual answer.",
            "qualifyingLines": selected,
        },
    )
    if seal:
        return
    frozen = artifacts.read(out / "freeze.json")
    assert frozen["packetsSHA256"] == artifacts.filehash(out / "packets.json")
    rows = []
    for r in artifacts.read(out / "packets.json"):
        identity = r["id"]
        val = gold[identity]
        doc = val["doc"]
        needed = selected[identity]
        if not needed:
            continue
        for arm in study.ARMS:
            visible = visible_ranges(r["arms"][arm])
            found = [contains(visible, (doc, n), 0, len(m.lines[doc][n - 1])) for n in needed]
            rows.append(
                {
                    "id": identity,
                    "arm": arm,
                    "linked": bool(val["edges"]),
                    "requiredLines": len(needed),
                    "visibleLines": sum(found),
                    "firstThree": all(found[:3]),
                    "complete": all(found),
                }
            )
    metrics = {}
    for name in ("all", "linked", "unlinked"):
        for arm in study.ARMS:
            group = [r for r in rows if r["arm"] == arm and (name == "all" or r["linked"] == (name == "linked"))]
            metrics[name + "/" + arm] = {
                "n": len(group),
                "firstThree": sum(r["firstThree"] for r in group),
                "complete": sum(r["complete"] for r in group),
                "meanFractionOfDirectLinesVisible": round(
                    mean(r["visibleLines"] / r["requiredLines"] for r in group), 4
                )
                if group
                else None,
            }
    artifacts.write_once(
        out / "direct-answer-sensitivity.json",
        {
            "designSHA256": artifacts.filehash(manifest),
            "packetSHA256": frozen["packetsSHA256"],
            "metrics": metrics,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seal", action="store_true")
    run(cli.parse_args().seal)
