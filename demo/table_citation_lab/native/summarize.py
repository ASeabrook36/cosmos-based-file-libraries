"""Compute paired outcomes and reopen labels actually cited in the model answers against native Office files."""

import argparse
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean, median

from demo.table_citation_lab.native import prepare
from fli_demo.compact_table_citations_mcp import render_binding
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer


def summarize(root, fixture, library_id):
    packets = {(r["id"], r["arm"]): r for r in prepare.read(root / "packets.json")}
    gold = {q["id"]: q for q in prepare.read(fixture / "questions.json")}
    reviews = prepare.read(root / "reviews.json")
    grades = {(r["tier"], r["id"], r["arm"]): r for r in reviews["rows"]}
    totals, all_bound = {}, []
    with tempfile.TemporaryDirectory() as tmp:
        location = Path(tmp) / "index"
        build(fixture / "originals", location)
        server = NativeTableCitationServer(location / "corpus", fixture / "originals", library_id=library_id)
        try:
            for model in ("luna", "sol"):
                answers = prepare.read(root / model / "answers.json")
                totals[model] = {}
                for arm in dict.fromkeys(p["arm"] for p in packets.values()):
                    rows = [a for a in answers if a["arm"] == arm]
                    metrics = Counter()
                    for a in rows:
                        q, p, review = gold[a["id"]], packets[a["id"], arm], grades[model, a["id"], arm]
                        metrics.update(
                            supported=int(review["supported"]),
                            correct=int(review["correct"]),
                            offered=len(p["targets"]),
                        )
                        binding = render_binding(a["answer"], p["targets"])
                        assert (
                            list(binding["citations"]) == review["used"]
                            and binding["unresolved"] == review["unresolved"]
                        )
                        matched = 0
                        for alias in binding["citations"]:
                            opened = server.call("open_row_citation", {"citation": alias, "binding": binding})
                            orig = opened["native"]
                            if (
                                orig["file"] == q["file"]
                                and orig.get("table", orig.get("sheet")) == q["section"]
                                and orig["physicalRow"] in q["rows"]
                            ):
                                matched += 1
                        metrics.update(
                            citedOriginalTargets=len(binding["citations"]),
                            citedGoldTargets=matched,
                            unresolvedAliases=len(binding["unresolved"]),
                            answersUsingAlias=int(bool(binding["citations"])),
                        )
                        if binding["citations"] or binding["unresolved"]:
                            all_bound.append({"tier": model, "id": q["id"], "arm": arm, "binding": binding})
                    metrics = dict(metrics)
                    metrics.update(
                        n=len(rows),
                        meanPacketTokens=round(mean(packets[a["id"], arm]["packetTokens"] for a in rows), 1),
                        meanModelSeconds=round(mean(a["elapsedMs"] for a in rows) / 1000, 3),
                        medianModelSeconds=round(median(a["elapsedMs"] for a in rows) / 1000, 3),
                    )
                    metrics["meanTokens"] = {k: round(mean(a["usage"][k] for a in rows), 1) for k in rows[0]["usage"]}
                    totals[model][arm] = metrics
        finally:
            server.close()
    return {
        "summary.json": {
            "tiers": totals,
            "blindedReviewCases": reviews["distinctCases"],
            "adjudicatedAnswers": sum(r["adjudicated"] for r in grades.values()),
        },
        "answer-bindings.json": all_bound,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sparse", action="store_true")
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    folder = prepare.HERE / "sparse" if args.sparse else prepare.HERE
    record = prepare.RECORD / "sparse" if args.sparse else prepare.RECORD
    library_id = "native-sparse-2026" if args.sparse else prepare.LIB
    for name, value in summarize(record, folder, library_id).items():
        if args.verify or (record / name).exists():
            assert prepare.read(record / name) == value
        else:
            prepare.save(record / name, value)
    print((record / "summary.json").read_text())


if __name__ == "__main__":
    main()
