"""Replay real CSV ingestion and compare the original extracted rows each reader returned for one human question."""

import argparse
import asyncio

from demo.library_transfer.eval import library_csv_finance as trial
from demo.library_transfer.eval import study
from fli.extraction import extract


def show(qid, cap, arms):
    out = trial.OUT
    assert study.filehash(out / "views.json") == study.read(out / "freeze.json")["viewsSHA256"]
    views = {r["arm"]: r for r in study.read(out / "views.json") if r["id"] == qid and r["cap"] == cap}
    if not views:
        raise ValueError("Unknown archived question")
    first = next(iter(views.values()))
    name = first["document"]
    original = out / "corpus" / name
    metadata = study.read(out / "sources.json")[name]
    assert study.filehash(original) == metadata["sha256"]
    parsed = asyncio.run(extract(original.read_bytes(), filename=name, content_type="text/csv"))
    assert parsed.outcome == "ok" and study.qc.digest(parsed.text.encode()) == metadata["extractedTextSHA256"]
    question = next(
        q["question"] for q in study.read(study.root_for(first["genre"]) / "questions.json") if q["id"] == qid
    )
    results = {r["arm"]: r for r in study.read(out / "results.json")["rows"] if r["id"] == qid and r["cap"] == cap}
    print(question, name, sep="\n")
    for arm in arms:
        view, score = views[arm], results[arm]
        print("\n" + arm)
        print(view["text"])
        print(
            f"{view['tokens']} source tokens. Both original operands: {score['operands']}. "
            f"Both operands and their governing labels: {score['withLabels']}."
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--question", default="00a60f91-b2d2-4bc5-acc4-69121abf68a9")
    p.add_argument("--budget", type=int, choices=trial.CAPS, default=160)
    p.add_argument(
        "--arms",
        nargs="+",
        choices=trial.ARMS,
        default=["v500_neighbors", "labeled_rows", "labeled_headers", "original_grid_rows"],
    )
    args = p.parse_args()
    show(args.question, args.budget, args.arms)
