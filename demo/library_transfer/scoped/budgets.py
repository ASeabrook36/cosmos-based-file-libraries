"""Exploratory scoped vs whole-library curve at prospectively fixed lower evidence caps."""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from .reader import ScopedLibrary


def read(path):
    return json.loads(path.read_text())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--cache", required=True, type=Path)
    a = p.parse_args()
    fixture = a.root / "published/A"
    docs = read(fixture / "provenance.json")["files"]
    questions = read(a.root / "external-a/questions.json")
    assert all(set(row) == {"id", "question"} for row in questions)
    official = {q["id"]: q for q in read(fixture / "gold.json") if q["coordinateCoverageAvailable"]}
    finance = {q["id"]: q for q in read(Path(__file__).with_name("finance-a-witnesses.json"))["questions"]}
    audit = read(Path(__file__).parents[1] / "public_panel/audit-a.json")
    excluded = {r["id"] for r in audit["rows"] if r["classification"] != "valid"}
    groups = defaultdict(list)
    with DenseEncoder(a.cache) as enc:
        library = ScopedLibrary(fixture / "corpus", enc, docs)
        try:
            lines = library.global_index.lines
            for doc in docs:
                library.get_engine(doc)
            with gzip.open(a.root / "scoped-a-budget-receipts.jsonl.gz", "wt") as receipts:
                for i, q in enumerate(questions):
                    qid = q["id"]
                    query = q["question"]
                    for budget in (450, 600, 750, 900):
                        conditions = [
                            (arm, scope) for arm in ("flat", "nearby", "structure") for scope in ("global", "named")
                        ]
                        for arm, scope in conditions[i % 6 :] + conditions[: i % 6]:
                            if scope == "named":
                                packet = library.packet(query, arm, budget)
                            else:
                                packet = library.global_index.packet(query, arm, budget)
                            assert packet["tokens"] == tokens(packet["text"]) and packet["tokens"] <= budget
                            orig = official.get(qid) or finance.get(qid)
                            full = packet_result(orig, packet, lines)["wholeWitnessesExposed"] if orig else None
                            row = dict(
                                id=qid,
                                genre=orig.get("genre", "finance") if orig else "fiction",
                                budget=budget,
                                arm=arm,
                                scope=scope,
                                tokens=packet["tokens"],
                                ms=packet["retrievalMs"],
                                complete=full,
                            )
                            groups[f"{scope}/{arm}/{budget}"].append(row)
                            receipts.write(json.dumps({**row, "packet": packet}, ensure_ascii=False) + "\n")
        finally:
            library.close()
    stats = {}
    for condition, rows in groups.items():
        stats[condition] = {"meanEvidenceTokens": mean(r["tokens"] for r in rows), "n": len(rows)}
        for label, ids in [
            ("official32", official),
            ("officialAudited24", official.keys() - excluded),
            ("supplementaryFinance8", finance),
        ]:
            rs = [r for r in rows if r["id"] in ids]
            stats[condition][label] = {"complete": sum(r["complete"] for r in rs), "n": len(rs)}
    raw = a.root / "scoped-a-budget-receipts.jsonl.gz"
    (a.root / "scoped-a-budget-curve.json").write_text(
        json.dumps({"conditions": stats, "receiptsSHA256": hashlib.sha256(raw.read_bytes()).hexdigest()}, indent=2)
        + "\n"
    )
    for cond, item in stats.items():
        print(
            cond,
            item["official32"]["complete"],
            item["supplementaryFinance8"]["complete"],
            round(item["meanEvidenceTokens"]),
        )


if __name__ == "__main__":
    main()
