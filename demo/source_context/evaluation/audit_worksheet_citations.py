"""Check which independent native data rows and owning headings were explicitly cited in worksheet answers."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "demo/source_context"
FIRST = re.compile(r"(?<![\w.%-])([\w.%-]+\.md):L(\d+)(?:[-–]L?(\d+))?")
FOLLOW = re.compile(r"\s*[,;]\s*L(\d+)(?:[-–]L?(\d+))?")
PANELS = {
    "census": ("local-context-census-20261203.json", STUDY / "libraries/census/evaluation"),
    "holdout": ("local-context-worksheet-cells-20261203.json", STUDY / "public_census/holdout/evaluation"),
}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def references(text):
    for m in FIRST.finditer(text):
        name, lo, hi = m.groups()
        yield name, int(lo), int(hi or lo), False
        end = m.end()
        while more := FOLLOW.match(text, end):
            a, b = more.groups()
            yield name, int(a), int(b or a), True
            end = more.end()


def original_lines(refs, docs):
    lines = set()
    for doc, a, b, _ in refs:
        if doc in docs and 1 <= a <= b <= len(docs[doc]):
            lines.update((doc, n) for n in range(a, b + 1))
    return lines


def audit(name):
    filename, evaluation = PANELS[name]
    record = ROOT / "records" / filename
    card = read(record)
    gold = {q["id"]: q for q in read(evaluation / "gold.json")}
    folder = STUDY / "libraries/census"
    docs = {p.name: p.read_text().splitlines() for p in (folder / "corpus").glob("*.md")}
    grids = {doc: read(folder / "provenance" / (doc + ".grid.json")) for doc in docs}
    stats = defaultdict(Counter)
    rows = []
    for t in card["trials"]:
        mode = t.get("method", t.get("config"))
        q = gold[t["id"]]
        refs = list(references(t["answer"]))
        visible_refs = (
            t["sourceCitations"] if "sourceCitations" in t else [r for c in t["calls"] for r in c.get("sources", [])]
        )
        visible = original_lines((m for v in visible_refs for m in references(v)), docs)
        cited = visible & original_lines(refs, docs)
        unexpanded = visible & original_lines((r for r in refs if not r[-1]), docs)
        cases = []
        for c in q["claims"]:
            if c.get("abstention"):
                continue
            required = set()
            for e in c["evidence"]:
                d, a, b = e["file"], e["start"], e["end"]
                assert "\n".join(docs[d][a - 1 : b]) == e["quote"]
                required.update((d, n) for n in range(a, b + 1))
            data = {item for item in required if str(item[1]) in grids[item[0]]["rowLabels"]}
            if not data:
                continue
            cases.append(
                {
                    "claim": c["id"],
                    "dataRowVisible": data <= visible,
                    "dataRowCited": data <= cited,
                    "dataRowCitedWithFullNamesOnly": data <= unexpanded,
                    "allAuthoredLinesVisible": required <= visible,
                    "allAuthoredLinesCited": required <= cited,
                }
            )
        n = stats[t["model"], mode]
        n["answers"] += 1
        n["strictPasses"] += int(t["pass"])
        n["abbreviatedReferences"] += sum(r[-1] for r in refs)
        if cases:
            n["answersWithNativeRowTargets"] += 1
            for k in cases[0].keys() - {"claim"}:
                n[k] += all(c[k] for c in cases)
        rows.append(
            {
                "id": t["id"],
                "model": t["model"],
                "method": mode,
                "claims": cases,
                "abbreviatedReferences": [list(r[:3]) for r in refs if r[-1]],
            }
        )
    return {
        "primarySHA256": sha(record),
        "goldSHA256": sha(evaluation / "gold.json"),
        "byModel": {
            m: {a: dict(sorted(s.items())) for (t, a), s in stats.items() if t == m}
            for m in sorted({x[0] for x in stats})
        },
        "trials": rows,
        "scope": "Separate answer-level source-path sensitivity. All requested positive native data rows, "
        "and then all original lines selected by the independent author, must both be visible and cited somewhere "
        "in the answer. Phrases, values and logical correctness use the original blinded grading. An equivalent "
        "original location can support a claim without matching the author's chosen proof.",
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("panel", choices=PANELS)
    args = ap.parse_args()
    out = audit(args.panel)
    target = ROOT / "records" / ("local-context-" + args.panel + "-cell-citations-20261203.json")
    target.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(json.dumps(out["byModel"], indent=2))
