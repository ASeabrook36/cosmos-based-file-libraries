"""Replay a source-only choice of reader tier on already matched live answers, without a model call."""

import argparse
import calendar
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

from fli_demo.native_source import load_map
from fli_demo.table_lookup_mcp import FamilyLibrary
from fli_demo.table_search import fiscal_years

ROOT = Path(__file__).resolve().parents[3]
LIBRARIES = ROOT / "demo/source_context/libraries"
RECORDS = ROOT / "records"
SMALL, LARGE = "gpt-6-luna", "gpt-6.2-sol"
BLOCKS = {
    "native-travel": ("local-context-native-native-travel-20261203.json", "rows"),
    "zip-collisions": ("local-native-mcp-zip-collisions-20261203.json", "family_typed"),
}
MONTHS = {
    alias.casefold(): calendar.month_abbr[n]
    for n in range(1, 13)
    for alias in (calendar.month_name[n], calendar.month_abbr[n])
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def rows(lib, key, year, field):
    packet = lib.lookup("Zip", key, fiscal_year=year)
    if not packet["match"]["complete"] or not packet["match"]["matchedRows"]:
        return None
    matched = []
    for row in lib.keys.bound_values(packet):
        values = {c["label"]: c["value"] for c in row["cells"]}
        if not values.get(field):
            return None
        matched.append((tuple((c["label"], c["value"]) for c in row["cells"]), values[field], row["rowCitation"]))
    return matched


def choose(q, full, sample):
    high = {"model": LARGE}
    years = fiscal_years(q)
    identifiers = set(re.findall(r"(?<!\d)\d{5}(?!\d)", q))
    if len(years) != 1 or len(identifiers) != 1 or not re.search(r"\bzip\b", q, re.I):
        return {**high, "reason": "Requires other sources, keys or editions"}
    words = set(re.findall(r"[a-z]+", q.casefold()))
    fields = {v for k, v in MONTHS.items() if k in words}
    if "meals" in words:
        fields.add("Meals")
    if len(fields) != 1 or words & {"why", "names", "named", "pair", "matches", "breakdown", "relationship"}:
        return {**high, "reason": "Requires more than one simple printed measure"}
    key, year, field = next(iter(identifiers)), next(iter(years)), fields.pop()
    entire, subset = rows(full, key, year, field), rows(sample, key, year, field)
    if not entire or not subset or Counter(x[0] for x in entire) != Counter(x[0] for x in subset):
        return {**high, "reason": "Complete matching rows unavailable to the answering model"}
    amounts = sorted({x[1] for x in entire})
    return {
        "model": SMALL if len(amounts) == 1 else LARGE,
        "reason": "Every complete original row agrees" if len(amounts) == 1 else "Competing original amounts",
        "field": field,
        "key": key,
        "edition": year,
        "distinctValues": amounts,
        "originalRows": len(entire),
        "citableSampleRows": [v[2] for v in subset],
    }


def decisions(full_path):
    original = FamilyLibrary(full_path / "corpus", "family")
    seals = {}
    for name in ("zip26.xlsx.md", "zip27.xlsx.md"):
        m = load_map(full_path, name)
        assert m["selection"] == "complete"
        seals[name] = m["sourceSHA256"]
    choices = {}
    for block in BLOCKS:
        sample = FamilyLibrary(LIBRARIES / block / "corpus", "family")
        assert all(load_map(LIBRARIES / block, src)["sourceSHA256"] == sig for src, sig in seals.items())
        path = LIBRARIES / block / "evaluation/questions.json"
        choices[block] = {
            "questionsSHA256": sha(path),
            "decisions": {q["id"]: choose(q["question"], original, sample) for q in read(path)},
        }
    return {
        "implementationSHA256": sha(Path(__file__)),
        "protocolSHA256": sha(LIBRARIES.parent / "routing-protocol.md"),
        "originalWorkbookSHA256": seals,
        "blocks": choices,
    }


def stats(trials):
    counts = Counter()
    for t in trials:
        counts.update(t["usage"])
    return {
        "questions": len(trials),
        "fullySupported": sum(t["pass"] for t in trials),
        "allFactsCorrect": sum(all(c["correct"] for c in t["grade"]["claims"]) for t in trials),
        "modelCounts": dict(Counter(t["model"] for t in trials)),
        "medianObservedSeconds": median(t["elapsedSeconds"] for t in trials),
        "sumObservedSeconds": round(sum(t["elapsedSeconds"] for t in trials), 3),
        "providerTokens": dict(counts),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "publish"])
    p.add_argument("--complete-library", type=Path, required=True)
    p.add_argument("--selection", type=Path, default=RECORDS / "local-reader-routing-selection-20261203.json")
    p.add_argument("--output", type=Path, default=RECORDS / "local-reader-routing-replay-20261203.json")
    args = p.parse_args()
    selections = decisions(args.complete_library)
    if args.stage == "freeze" and not args.selection.exists():
        write(args.selection, selections)
    assert read(args.selection) == selections
    if args.stage == "freeze":
        print({b: dict(Counter(d["model"] for d in v["decisions"].values())) for b, v in selections["blocks"].items()})
        return
    results = {}
    for block, (file, profile) in BLOCKS.items():
        score = read(RECORDS / file)
        answers = {(t["id"], t["model"]): t for t in score["trials"] if t["config"] == profile}
        chosen = selections["blocks"][block]["decisions"]
        assert len(answers) == len(chosen) * 2
        policies = {
            label: [answers[q, assigned or d["model"]] for q, d in chosen.items()]
            for label, assigned in [("alwaysSmall", SMALL), ("sourceRouted", None), ("alwaysLarge", LARGE)]
        }
        results[block] = {
            "record": file,
            "recordSHA256": sha(RECORDS / file),
            "nativeConfig": profile,
            "policies": {k: stats(v) for k, v in policies.items()},
            "byQuestion": {
                q: {
                    "selected": d["model"],
                    "smallPass": answers[q, SMALL]["pass"],
                    "largePass": answers[q, LARGE]["pass"],
                }
                for q, d in chosen.items()
            },
        }
    write(
        args.output,
        {"selectionSHA256": sha(args.selection), "results": results, "newModelCalls": 0, "azureSpendUSD": 0},
    )
    print({k: v["policies"] for k, v in results.items()})


if __name__ == "__main__":
    main()
