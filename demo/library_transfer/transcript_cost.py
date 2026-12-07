"""Separate actual provider usage from descriptive lean-client token estimates for recorded interactive answers."""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.reader.engine import tokens


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--stage", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    design = json.loads((a.stage / "design.json").read_bytes())
    qs = {r["id"]: r for r in json.loads((a.stage / "packets.json").read_bytes())}
    answers = json.loads((a.stage / "answers.json").read_bytes())
    rows = defaultdict(list)
    for ans in answers:
        q = qs[ans["id"]]
        history = (
            design["instructions"]
            + "\n\nQuestion\n"
            + q["question"]
            + "\n\nOpening source excerpts\n"
            + q[ans["arm"]]["text"]
        )
        initial = tokens(history)
        replay = initial
        reads = 0
        for op in ans["followups"]:
            optext = compact({"tool": op["tool"], "arguments": op["args"]})
            visible = op["packet"]["text"]
            reads += tokens(visible)
            history += "\n" + optext + "\n" + visible
            replay += tokens(history)
        answer = tokens(ans["answer"])
        u = ans["usage"]
        rows[ans["arm"]].append(
            {
                "initialBodyTokens": initial,
                "additionalSourceTokens": reads,
                "oncePerVisibleToken": tokens(history) + answer,
                "fullHistoryAtEachToolRound": replay + answer,
                "actualOverallProviderTokens": u["input_tokens"] + u["output_tokens"],
            }
        )
    summary = {arm: {k: round(statistics.mean(x[k] for x in rs), 1) for k in rs[0]} for arm, rs in rows.items()}
    info = {
        "scope": (
            "cl100k estimates for the question, visible sources, successful tool actions and final text. "
            "The estimates omit API framing, tool schemas, hidden reasoning, failed calls and host overhead. "
            "Provider totals are actual recorded input and output. No new model inference was performed."
        ),
        "means": summary,
    }
    a.out.write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
