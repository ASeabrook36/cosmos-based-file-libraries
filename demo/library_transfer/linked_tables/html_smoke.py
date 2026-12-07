"""Measure ingestion and revision reopens on locally installed upstream manuals."""

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path
from time import perf_counter

from .html_ingest import HTMLLibrary, digest
from .html_search import compact


def measure(root):
    t = perf_counter()
    lib = HTMLLibrary(root)
    built = perf_counter() - t
    times = []
    statuses = Counter()
    reasons = Counter()
    for e in lib.links:
        method = "row" if e.row_id else "prose"
        statuses[f"{method}/{e.status}"] += 1
        if e.reason:
            reasons[e.reason] += 1
        if e.status == "resolved":
            t = perf_counter()
            got = lib.open_link(e.id, e.target_ids[0])
            times.append((perf_counter() - t) * 1000)
            assert len(got["targets"]) == 1 and got["targets"][0]["id"] == e.target_ids[0]
            assert got["source"]["id"] == e.source_id and got["anchor_html"] and got["destination"]["revision"]
    revisions = {k: v.revision for k, v in lib.documents.items()}
    return dict(
        directory=str(root),
        documents=len(revisions),
        sourceRevisions=revisions,
        sourceBytes=sum((root / k).stat().st_size for k in revisions),
        units=len(lib.units),
        rows=len(lib.rows),
        proseAndHeadings=len(lib.prose),
        links=len(lib.links),
        sourceKindAndStatus=dict(statuses),
        reasons=dict(reasons),
        skipped=lib.skipped,
        ingestSeconds=built,
        reopened=len(times),
        medianVerifiedSingleTargetReopenMs=statistics.median(times) if times else None,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directories", type=Path, nargs="+")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = dict(
        libraries=[measure(x.resolve()) for x in args.directories],
        measurement=(
            "Original byte hash verification and first logical candidate per resolved href. "
            "No independent answer judgments."
        ),
        code={k: digest(Path(__file__).with_name(k).read_bytes()) for k in ("html_smoke.py", "html_ingest.py")},
    )
    if args.output:
        with args.output.open("x") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
    else:
        print(compact(result))


if __name__ == "__main__":
    main()
