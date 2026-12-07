"""Compare verbatim key coverage for held-out readers without treating it as answer accuracy."""

import argparse
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.minimal_evidence.exposure import covers, packet_ranges


def read(p):
    return json.loads(p.read_bytes())


def evaluate(fixture, packets, minimal=None):
    gold = {q["id"]: q for q in read(fixture / "gold.json")}
    docs = {
        p.relative_to(fixture / "corpus").as_posix(): (
            p.read_text().splitlines(),
            hashlib.sha256(p.read_bytes()).hexdigest(),
        )
        for p in (fixture / "corpus").rglob("*.md")
    }
    lines = {k: v[0] for k, v in docs.items()}
    composite = {}
    if minimal:
        lock = read(minimal.with_name("lock.json"))
        assert hashlib.sha256(minimal.read_bytes()).hexdigest() == lock["compositeKeySHA256"]
        composite = {q["id"]: q for q in read(minimal)}
    raw = defaultdict(list)
    for q in read(packets):
        for arm, packet in q["arms"].items():
            exact = packet_result(gold[q["id"]], packet, lines).get("wholeWitnessesExposed")
            item = dict(id=q["id"], tokens=packet["tokens"], whole=exact)
            if q["id"] in composite:
                intervals = packet_ranges(packet, docs)
                item["composite"] = all(
                    any(all(covers(s, intervals) for s in v) for v in [fact["evidence"], *fact["alternatives"]])
                    for fact in composite[q["id"]]["facts"]
                )
            raw[arm].append(item)
    return {
        arm: {
            "meanSourceTokens": round(statistics.mean(x["tokens"] for x in cases), 1),
            **{
                measure: {
                    "yes": sum(x.get(measure) is True for x in cases),
                    "scorable": sum(x.get(measure) is not None for x in cases),
                }
                for measure in ("whole", "composite")
                if any(x.get(measure) is not None for x in cases)
            },
        }
        for arm, cases in raw.items()
    }


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--records", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    r = a.records
    here = Path(__file__).parent
    panels = {
        "primary": here / "fixture",
        "unscoped": r / "unscoped-fixture",
        "scope-a": r / "published/A",
        "scope-c": r / "published/C",
    }
    out = {}
    for comparison, names in {
        "bge": ("primary", "unscoped", "scope-c"),
        "span": ("primary", "unscoped", "scope-a"),
        "local-catalogue": ("primary", "unscoped", "scope-a"),
        "proposition": ("primary", "unscoped"),
    }.items():
        val = {}
        for name in names:
            p = (
                r / (f"{comparison}-{name}-views.json")
                if comparison != "local-catalogue"
                else r / ("local-catalogue-" + name.replace("scope-a", "public-a")) / "views.json"
            )
            if p.exists():
                val[name] = evaluate(
                    panels[name], p, here / "minimal_evidence/question-composite.json" if name == "primary" else None
                )
        out[comparison] = val
    a.out.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
