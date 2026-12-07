"""Compare source-identical, named-file retrieval ablations on published A."""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.reader.engine import tokens


def read(p):
    return json.loads(p.read_text())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    a = cli.parse_args()
    root = a.root
    fixture = root / "published/A"
    gold = {q["id"]: q for q in read(fixture / "gold.json")}
    lines = {p.name: p.read_text().splitlines() for p in (fixture / "corpus").glob("*.md")}
    audit = read(Path(__file__).parents[1] / "public_panel/audit-a.json")
    excluded = {r["id"] for r in audit["rows"] if r["classification"] != "valid"}
    old = {}
    for path in [
        root / "external-a/reader-packets.json",
        root / "external-a-aliases-packets.json",
        root / "external-a-bundle-comparison.json",
    ]:
        for row in read(path):
            arms = old.setdefault(row["id"], {})
            for name, packet in row["arms"].items():
                if name in arms:
                    assert packet["text"] == arms[name]["text"]
                arms[name] = packet
    scoped = read(root / "scoped-a-packets.json")
    rows = []
    for q in scoped:
        qid = q["id"]
        gg = gold[qid]
        variants = dict(q["arms"])
        for name in list(q["arms"]):
            if name in old[qid]:
                variants["previous-" + name] = old[qid][name]
        for arm, pack in variants.items():
            assert pack["tokens"] == tokens(pack["text"])
            scores = packet_result(gg, pack, lines)
            rows.append(
                dict(
                    id=qid,
                    genre=gg["genre"],
                    arm=arm,
                    coordinate=gg["coordinateCoverageAvailable"],
                    auditSensitivity=qid not in excluded,
                    scopedDocument=q["arms"]["flat"]["resolvedDocument"],
                    sources=len({r["document"] for r in pack["sources"]}),
                    tok=pack["tokens"],
                    ms=pack["retrievalMs"],
                    full=scores.get("wholeWitnessesExposed"),
                    keyedDocs=scores.get("keyedDocumentsExposed"),
                )
            )
    assembled = {}
    for cohort, sub in [("all", rows), ("sensitivity", [r for r in rows if r["auditSensitivity"]])]:
        groups = defaultdict(list)
        for r in sub:
            groups[r["arm"]].append(r)
        metric = {}
        for arm, records in groups.items():
            coord = [r for r in records if r["coordinate"]]
            by_genre = {}
            for genre in set(r["genre"] for r in coord):
                rs = [r for r in coord if r["genre"] == genre]
                by_genre[genre] = [sum(r["full"] for r in rs), len(rs)]
            metric[arm] = dict(
                n=len(records),
                coordinateN=len(coord),
                complete=sum(r["full"] for r in coord),
                keyedDocuments=sum(r["keyedDocs"] for r in coord),
                meanSourceDocuments=statistics.mean(r["sources"] for r in records),
                medianMs=statistics.median(r["ms"] for r in records),
                meanTokens=statistics.mean(r["tok"] for r in records),
                byGenre=by_genre,
            )
        pairs = {}
        for arm, records in groups.items():
            prev = "previous-" + arm
            if prev in groups:
                control = {r["id"]: r["full"] for r in groups[prev] if r["coordinate"]}
                wins = [r["id"] for r in records if r["coordinate"] and r["full"] and not control[r["id"]]]
                losses = [r["id"] for r in records if r["coordinate"] and not r["full"] and control[r["id"]]]
                pairs[arm] = dict(wins=wins, losses=losses)
        assembled[cohort] = {"metrics": metric, "paired": pairs}
    (root / "scoped-a-exposure.json").write_text(json.dumps({"cohorts": assembled, "rows": rows}, indent=2) + "\n")
    for arm, v in assembled["all"]["metrics"].items():
        print(arm, v["complete"], v["coordinateN"], round(v["meanTokens"], 1))


if __name__ == "__main__":
    main()
