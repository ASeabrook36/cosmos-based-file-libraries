"""Verify actual answer-bound comparison openings and report eligible results apart from refusal controls."""

import argparse
import tempfile
from pathlib import Path
from statistics import mean

from demo.table_citation_lab.native.coordinate_check import answer_lines
from demo.table_citation_lab.native.groups.prepare import HERE, LIB, RECORD
from demo.table_citation_lab.native.prepare import read, save
from fli_demo.compact_table_citations_mcp import render_binding
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_groups import NativeComparisonServer


def evaluate(temp):
    sources = HERE / "originals"
    build(sources, temp)
    opener = NativeComparisonServer(temp / "corpus", sources, library_id=LIB)
    packets = {(p["id"], p["arm"]): p for p in read(RECORD / "packets.json")}
    audit = {a["id"]: a for a in read(RECORD / "packet-audit.json")["queries"]}
    grades = {(g["tier"], g["id"], g["arm"]): g for g in read(RECORD / "reviews.json")["rows"]}
    rows = []
    saved = []
    try:
        for tier in ("luna", "sol"):
            for a in read(RECORD / tier / "answers.json"):
                qid, arm = a["id"], a["arm"]
                p = packets[qid, arm]
                b = render_binding(a["answer"], p["targets"])
                assert list(b["citations"]) == grades[tier, qid, arm]["used"]
                groups = 0
                for label, target in b["citations"].items():
                    opened = opener.call("open_row_citation", {"citation": label, "binding": b})
                    assert opened["citation"] == target
                    if opened["kind"] == "native_complete_table_group":
                        assert [r["physicalRow"] for r in opened["native"]["members"]] == audit[qid]["originalRows"]
                        groups += 1
                saved.append({"id": qid, "arm": arm, "tier": tier, "binding": b})
                cited = answer_lines(a["answer"], p)
                gold = set(audit[qid]["requiredSnapshotLines"])
                rows.append(
                    {
                        "id": qid,
                        "tier": tier,
                        "arm": arm,
                        "eligible": audit[qid]["groupOffered"],
                        "explicitlyCoversGold": gold <= set(cited),
                        "missing": sorted(gold - set(cited)),
                        "setCited": bool(groups),
                        "issuedCitationsCited": len(b["citations"]),
                        "unresolved": b["unresolved"],
                        "correct": grades[tier, qid, arm]["correct"],
                        "supported": grades[tier, qid, arm]["supported"],
                        "packetTokens": p["packetTokens"],
                        "inputTokens": a["usage"]["input_tokens"],
                        "outputTokens": a["usage"]["output_tokens"],
                        "modelSeconds": a["elapsedMs"] / 1000,
                    }
                )
    finally:
        opener.close()
    scores = []
    for tier in ("luna", "sol"):
        for arm in ("individual", "set"):
            for cohort in ("all", "eligible", "controls"):
                group = [
                    r
                    for r in rows
                    if r["tier"] == tier
                    and r["arm"] == arm
                    and (cohort == "all" or r["eligible"] == (cohort == "eligible"))
                ]
                totals = {
                    k: sum(r[k] for r in group)
                    for k in ("correct", "supported", "setCited", "explicitlyCoversGold", "issuedCitationsCited")
                }
                averages = {
                    k: round(mean(r[k] for r in group), 3)
                    for k in ("packetTokens", "inputTokens", "outputTokens", "modelSeconds")
                }
                scores.append(
                    {"tier": tier, "arm": arm, "cohort": cohort, "n": len(group), **totals, "means": averages}
                )
    return {"summary.json": {"scores": scores, "rows": rows}, "answer-bindings.json": saved}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        results = evaluate(Path(tmp) / "published")
    for name, value in results.items():
        p = RECORD / name
        if p.exists() or opts.verify:
            assert value == read(p)
        else:
            save(p, value)
    for r in results["summary.json"]["scores"]:
        if r["cohort"] != "controls":
            print(r)
