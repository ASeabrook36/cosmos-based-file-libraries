"""Freeze page retrieval and blind-grade citations against observed OCR positions for every arm."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.page_layout.reader import split_cells

HERE = Path(__file__).resolve().parent
GEOMETRY_RULES = (
    study.RULES
    + """
Positions are percentages of the printed page from its top-left corner. They are observed source metadata for visible
words. Use them to decide whether cited values, row labels or column labels actually belong together. The original
printed source may contain OCR errors. Give full support only for the value and relationship established by the
visible text at the reported positions. Each arm is reviewed using the same geometry convention.
"""
)


def neutral(answer, row, geometry):
    packet = row[answer["arm"]]
    by_loc = {}
    for s in packet["sources"]:
        doc = s["document"]
        m = geometry[doc]
        n = s["start_line"]
        assert m["revision"] == s["source_sha256"] and n == s["end_line"]
        if n < 2:
            continue
        original = m["lines"][n - 2]
        text = original["text"].replace("\r", " ").replace("\n", " ")
        lo, hi = s["start_char"], s["end_char"]
        assert text[lo:hi] == s["text"] and s["text"] in packet["text"]
        for cell in split_cells(n, text, original):
            a, b = max(lo, cell.start), min(hi, cell.end)
            if a >= b:
                continue
            x = round(100 * cell.x / m["width"])
            y = round(100 * cell.y / m["height"])
            by_loc[doc, n, a, b] = (x, y, text[a:b])
    return "\n".join(
        f"[{doc}:L{line}] (printed x={x}%, y={y}%) {text}" for (doc, line, _, _), (x, y, text) in sorted(by_loc.items())
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["freeze", "answer", "grade", "verify-answers", "verify-grades"])
    cli.add_argument("--stage", required=True)
    cli.add_argument("--fixture", type=lambda p: Path(p).resolve())
    cli.add_argument("--views", type=lambda p: Path(p).resolve())
    cli.add_argument("--mode", choices=("layout", "serial"), default="layout")
    cli.add_argument("--reuse")
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    a = cli.parse_args()
    out = study.root_for(a.stage)
    with study.context(out, a.stage), patch.object(study, "RULES", GEOMETRY_RULES):
        if a.action == "freeze":
            args = SimpleNamespace(
                arms=["flat", "nearby", a.mode + "900", a.mode + "500"],
                stage=a.stage,
                cap=900,
                reuse_baselines=a.reuse,
                packets_file=a.views,
                seal_file=[
                    Path(__file__).resolve(),
                    HERE / "protocol.md",
                    HERE / "prepare.py",
                    HERE / "reader.py",
                    HERE / "packets.py",
                ],
            )
            study.freeze(args, out, a.fixture)
        elif a.action in ["answer", "verify-answers"]:
            study.answers(out, a.stage, a.action == "answer", a.workers)
        else:
            design, _ = study.verify_seal(out)
            geometry = json.loads((study.ROOT / design["fixture"] / "geometry.json").read_bytes())
            study.grades(
                out, a.action == "grade", a.workers, visible_evidence=lambda ans, row: neutral(ans, row, geometry)
            )


if __name__ == "__main__":
    main()
