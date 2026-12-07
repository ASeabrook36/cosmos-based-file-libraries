"""Compute explicit line coverage against precommitted physical row targets after answer binding."""

import argparse
import re

from demo.table_citation_lab.native import prepare
from fli_demo.compact_table_citations_mcp import render_binding

LOCATION = re.compile(
    r"(?<![\w.])(?:(?P<doc>[\w.%+-]+\.md):)?L(?P<start>[1-9]\d*)(?:[-–]L?(?P<end>[1-9]\d*))?(?![\w.])"
)


def answer_lines(answer, packet):
    visible = {(s["document"], n) for s in packet["sources"] for n in range(s["start_line"], s["end_line"] + 1)}
    binding = render_binding(answer, packet["targets"])
    known = {packet["targets"][alias]: ", ".join(packet["resolutions"][alias]) for alias in binding["citations"]}
    text = binding["canonicalAnswer"]
    for token, original in known.items():
        text = text.replace(token, original)
    docs = {d for d, _ in visible}
    seen = set()
    prior = next(iter(docs)) if len(docs) == 1 else None
    for m in LOCATION.finditer(text):
        prior = m["doc"] or prior
        start, end = int(m["start"]), int(m["end"] or m["start"])
        span = {(prior, n) for n in range(start, end + 1)} if 0 <= end - start <= 10000 else set()
        if span and span <= visible:
            seen.update(span)
    return [f"{doc}:L{n}" for doc, n in sorted(seen)]


def check(sparse):
    root = prepare.RECORD / "sparse" if sparse else prepare.RECORD
    audit = prepare.read(root / "packet-audit.json")
    gold = {q["id"]: q["requiredSnapshotLines"] for q in audit["queries"]}
    packets = {(p["id"], p["arm"]): p for p in prepare.read(root / "packets.json")}
    result = {}
    for model in ("luna", "sol"):
        result[model] = []
        for a in prepare.read(root / model / "answers.json"):
            qid, arm = a["id"], a["arm"]
            visible = answer_lines(a["answer"], packets[qid, arm])
            missing = sorted(set(gold[qid]) - set(visible))
            result[model].append(
                {"id": qid, "arm": arm, "allGoldLinesExplicitlyCited": not missing, "missing": missing}
            )
    return root, result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sparse", action="store_true")
    opt = cli.parse_args()
    root, cases = check(opt.sparse)
    out = root / "coordinate-check.json"
    if out.exists():
        assert prepare.read(out) == cases
    else:
        prepare.save(out, cases)
    for model, rows in cases.items():
        print(
            model,
            {
                a: sum(x["allGoldLinesExplicitlyCited"] for x in rows if x["arm"] == a)
                for a in sorted({x["arm"] for x in rows})
            },
        )
