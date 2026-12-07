"""Separate sourced, partially answerable and unresolved conversation outcomes."""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.analysis import paired


def read(p):
    return json.loads(p.read_bytes())


def summary(records, panels):
    clusters = {}
    data = defaultdict(dict)
    flags = {}
    kind = {}
    for panel in panels:
        source = records / "conversations" / panel
        stage = records / ("conversation-" + panel.lower())
        refs = {r["id"]: r for r in read(source / "references.json")}
        valid = read(source / "validity.json")
        answers = {(r["id"], r["tier"], r["arm"]): r for r in read(stage / "answers.json")}
        for row in read(stage / "reviews.json")["rows"]:
            i = row["id"]
            t = row["tier"]
            arm = row["arm"]
            q = refs[i]
            clusters[i] = q["conversationId"]
            flags[i] = valid[i]["fairSensitivityIncluded"]
            kind[i] = q["answerability"]
            a = answers[i, t, arm]
            data[t, i][arm] = {
                **row,
                "genre": q["domain"],
                "wall": a["elapsedMs"] / 1000,
                "tokens": a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
            }
    predicates = {"all": lambda i: True, "validKeys": lambda i: flags[i]}
    for typ in sorted(set(kind.values())):
        predicates[typ.lower()] = lambda i, want=typ: kind[i] == want
    output = {}
    for name, include in predicates.items():
        subset = {k: v for k, v in data.items() if include(k[1])}
        arms = next(iter(subset.values())).keys()
        sums = {}
        for arm in arms:
            rows = [v[arm] for v in subset.values()]
            sums[arm] = dict(
                supported=sum(x["supported"] for x in rows),
                n=len(rows),
                meanTotalTokens=round(statistics.mean(x["tokens"] for x in rows), 1),
                medianSessionSeconds=round(statistics.median(x["wall"] for x in rows), 1),
            )
        output[name] = dict(
            arms=sums,
            comparisons={b: paired(subset, b, "structure", clusters) for b in ("flat", "nearby", "publisher")},
        )
    return output


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--records", type=Path, required=True)
    c.add_argument("--panels", nargs="+", choices=("A", "B"), required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    a.out.write_text(json.dumps(summary(a.records, a.panels), indent=2) + "\n")
