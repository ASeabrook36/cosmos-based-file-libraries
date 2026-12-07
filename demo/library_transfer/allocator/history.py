"""Reproduce historical calibration controls. All five fixture paths predate the transfer evaluation."""

import argparse
import bisect
import json
import re
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.reader import DenseEncoder, Engine

from .engine import CompactReader, compact_locations

STUDIES = {
    "governing_passage_trial/fixture": "corpus",
    "governing_passage_trial/holdout_v2": "corpus",
    "default_citation_trial/fixture": "originals",
    "frozen_transfer/prose": "originals",
    "frozen_transfer/tables": "originals",
}


class Original:
    def __init__(self, lines):
        self.body = "\n".join(lines)
        self.offsets = [0, *(m.end() for m in re.finditer("\n", self.body)), len(self.body) + 1]

    def matches(self, evidence):
        quote = r"\s+".join(re.escape(s) for s in evidence["quote"].split())
        lo = self.offsets[evidence.get("start_line", 1) - 1]
        hi = self.offsets[evidence.get("end_line", len(self.offsets) - 1)] - 1
        matches = [(lo + m.start(), lo + m.end()) for m in re.finditer(quote, self.body[lo:hi])]
        if "start_line" not in evidence and len(matches) != 1:
            raise ValueError(f"Ambiguous historical source quote: {evidence}")
        if not matches:
            raise ValueError(f"Missing historical source quote: {evidence}")
        return matches

    def included(self, matches, sources):
        intervals = sorted(
            (self.offsets[s["start_line"] - 1] + s["start_char"], self.offsets[s["end_line"] - 1] + s["end_char"])
            for s in sources
        )
        starts = [a for a, _ in intervals]
        for a, b in matches:
            visible = True
            for pos in range(a, b):
                index = bisect.bisect_right(starts, pos) - 1
                if not self.body[pos].isspace() and (index < 0 or intervals[index][1] <= pos):
                    visible = False
                    break
            if visible:
                return True
        return False


def summarize(rows):
    return dict(
        questions=len(rows),
        complete=sum(r["allEvidence"] for r in rows),
        facts=sum(r["facts"] for r in rows),
        meanTokens=round(mean(r["tokens"] for r in rows), 1),
        medianRetrievalMs=round(median(r["ms"] for r in rows), 2),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    args = cli.parse_args()
    demo = Path(__file__).resolve().parents[2]
    results = []
    for study, sources in STUDIES.items():
        directory = demo / study
        with DenseEncoder(args.cache) as encoder:
            e = Engine(directory / sources, encoder)
            try:
                originals = {d: Original(lines) for d, lines in e.lines.items()}
                for q in json.loads((directory / "gold.json").read_text()):
                    facts = [
                        [(z["document"], originals[z["document"]].matches(z)) for z in f["evidence"]]
                        for f in q["facts"]
                    ]
                    question = q["question"]
                    candidate = CompactReader(e).packet(question)
                    views = {"compact": candidate}
                    for arm in ("flat", "nearby", "structure"):
                        standard = e.packet(question, arm)
                        views[arm] = standard
                        views[arm + "_same_sources_compact_labels"] = compact_locations(standard, e.lines)
                        views[arm + "_matched"] = e.packet(question, arm, max(48, candidate["tokens"]))
                    for name, v in views.items():
                        units = [
                            all(
                                originals[d].included(matches, [s for s in v["sources"] if s["document"] == d])
                                for d, matches in groups
                            )
                            for groups in facts
                        ]
                        results.append(
                            dict(
                                study=study,
                                id=q["id"],
                                arm=name,
                                allEvidence=all(units),
                                facts=sum(units),
                                tokens=v["tokens"],
                                ms=v["retrievalMs"],
                            )
                        )
            finally:
                e.close()
    arms = sorted({r["arm"] for r in results})
    summary = {a: summarize([r for r in results if r["arm"] == a]) for a in arms}
    args.output.write_text(json.dumps({"historical": True, "summary": summary, "rows": results}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
