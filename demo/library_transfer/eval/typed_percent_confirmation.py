"""Confirm the frozen source packer on separate tables and a separate, independently authored arithmetic task."""

import argparse
import json
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from unittest.mock import patch

import numeric_table_opportunity as original
import study
import typed_table_reader as reader
import typed_table_trial as trial

OUT = study.root_for("typed-table-percent")
PARENT = study.root_for("typed-table-subtraction")
SOURCE = Path("/private/tmp/library-public-bench/tatqa.json")
BASE_SOLVE = reader.Table.solve
FORMULA = re.compile(
    rf"\s*[\(\[]\s*({original.NUMBER})\s*[-−]\s*({original.NUMBER})\s*[\)\]]\s*/"
    rf"\s*({original.NUMBER})(?:\s*\*\s*100)?\s*"
)


def rounded_percent(delta, denominator):
    return (100 * delta / denominator).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def solve(table, question, shown):
    if not re.search(r"percent|growth rate|%", question, re.I):
        return None
    normalized = re.sub(r"percent(?:age)?\s+(?=change|increase|decrease)", "", question, flags=re.I)
    normalized = re.sub(r"growth rate", "change", normalized, flags=re.I)
    proposed = BASE_SOLVE(table, normalized, shown)
    if proposed is None:
        return None
    a, b = proposed["cells"]
    assert tuple(a) in shown and tuple(b) in shown
    denominator = original.amount(table.grid[b[0]][b[1]])
    if not denominator:
        return None
    return dict(value=str(rounded_percent(original.amount(proposed["value"]), denominator)), cells=proposed["cells"])


def seal():
    assert study.filehash(SOURCE) == original.SOURCE_SHA
    first = study.read(study.root_for("numeric-table-opportunity") / "source-opportunity.json")
    frozen = study.read(PARENT / "design.json")
    assert frozen["software"][Path(reader.__file__).name] == study.filehash(Path(reader.__file__))
    exclude = {q["document"] for q in first["questions"]} | set(first["excludedInspectedDebugTables"])
    old_names = set(first["excludedPriorFileNames"])
    gold = []
    counts = Counter()
    for src in json.loads(SOURCE.read_bytes()):
        uid = src["table"]["uid"]
        name = "finance-" + original.order("finance", uid)[:10] + ".md"
        if uid in exclude or name in old_names:
            continue
        grid, _, _ = original.source_grid(src["table"]["table"])
        header = original.heading_count(grid)
        for q in src["questions"]:
            m = FORMULA.fullmatch(q["derivation"])
            if q["answer_type"] != "arithmetic" or q["answer_from"] != "table" or q["scale"] != "percent" or not m:
                continue
            counts["freshRawFormula"] += 1
            a, b, den = map(original.amount, m.groups())
            if not b or den != b or a == b or rounded_percent(a - b, b) != original.amount(q["answer"]):
                counts["ambiguousOrUnreproduced"] += 1
                continue
            coords = [
                [(r, c) for r, row in enumerate(grid) for c, v in enumerate(row) if original.amount(v) == n]
                for n in (a, b)
            ]
            if not header or not all(
                len(cs) == 1 and cs[0][0] >= header and cs[0][1] > 0 and grid[cs[0][0]][0] for cs in coords
            ):
                counts["unlocatedOrUncertainHeader"] += 1
                continue
            gold.append(
                dict(
                    id=q["uid"],
                    document=uid,
                    question=q["question"],
                    officialFormula=q["derivation"],
                    officialAnswer=q["answer"],
                    officialScale="percent",
                    zeroBasedSourceCells=[list(cs[0]) for cs in coords],
                )
            )
    assert not ({q["document"] for q in gold} & exclude)
    study.write_once(
        OUT / "coordinate-oracle.json", dict(questions=gold, counts=counts, sourceSHA256=original.SOURCE_SHA)
    )
    study.write_once(OUT / "questions.json", [{k: q[k] for k in ["id", "question", "document"]} for q in gold])
    design = dict(
        parentSHA256=study.filehash(PARENT / "design.json"),
        questions=len(gold),
        documents=len({q["document"] for q in gold}),
        neutralQuestionsSHA256=study.filehash(OUT / "questions.json"),
        oracleSHA256=study.filehash(OUT / "coordinate-oracle.json"),
        frozenSourcePackerSHA256=study.filehash(Path(reader.__file__)),
        servingTrialSHA256=study.filehash(Path(trial.__file__)),
        confirmationSHA256=study.filehash(Path(__file__)),
        budgets=list(original.BUDGETS),
        arms=list(trial.ARMS),
        questionSelection="Different source documents from subtraction and earlier projects. "
        "Official table-only (a-b)/b percent derivations, uniquely locatable operands, exact numeric reproduction "
        "at two reported decimal places. Formula and positions enter the grader only.",
        controls="Unchanged passage and typed views. All methods receive the same conservative published-year "
        "interpreter, same visible-cell addressing and ordinary percentage arithmetic.",
    )
    study.write_once(OUT / "design.json", design)
    return design


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["seal", "capture", "grade"])
    a = p.parse_args()
    with (
        patch.object(trial, "OUT", OUT),
        patch.object(trial, "PRIOR", OUT / "coordinate-oracle.json"),
        patch.object(trial, "seal", seal),
        patch.object(reader.Table, "solve", solve),
    ):
        if a.action == "seal":
            print(seal())
        elif a.action == "capture":
            trial.capture(SOURCE)
        else:
            trial.grade(SOURCE)
