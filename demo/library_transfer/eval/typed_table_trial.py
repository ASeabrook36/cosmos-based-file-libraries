"""Freeze equal-budget table views before grading original numeric answers and independently mapped cells."""

import argparse
import json
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numeric_table_opportunity as original
import study
import typed_table_reader as reader

from demo.library_transfer.public_panel.prepare import norm, order
from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens

OUT = study.root_for("typed-table-subtraction")
PRIOR = study.root_for("numeric-table-opportunity") / "source-opportunity.json"
ARMS = ("flat", "nearby", "raw_multiscale", "whole_else_raw", "ranked_rows", "typed_cells")


def seal():
    src = study.read(PRIOR)
    cases = [{k: q[k] for k in ("id", "question", "document")} for q in src["questions"]]
    study.write_once(OUT / "questions.json", cases)
    desc = dict(
        software={f.name: study.filehash(f) for f in [Path(__file__), Path(reader.__file__), Path(original.__file__)]},
        originalSHA256=original.SOURCE_SHA,
        oracleAuditSHA256=study.filehash(PRIOR),
        neutralQuestionsSHA256=study.filehash(OUT / "questions.json"),
        arms=ARMS,
        budgets=original.BUDGETS,
        reader="Known file, identical human question, same local hybrid model. Ranked rows preserve all columns. "
        "Typed cells restrict columns only when at least two stated years resolve to original headers. "
        "The table-first control returns the whole original table if it fits, otherwise short+long passages.",
        arithmetic="All readers use the same two-year row selector and Decimal subtraction over visible source. "
        "It can abstain. The passage controls also receive the exact row and column position of visible cells. "
        "The secondary calculation check scores the numeric value and selected operands.",
        grading="Report both operand cells, relevant original header and row labels, and numeric answer grounded in "
        "the exact original operands. This is exploratory on the same 92-question opportunity panel.",
    )
    # JSON arrays are the public representation and must replay without tuple/list differences.
    study.write_once(OUT / "design.json", json.loads(json.dumps(desc)))


def capture(path):
    seal()
    assert study.filehash(path) == original.SOURCE_SHA
    # Never expose upstream questions, derivations, reference answers or oracle-selected addresses to the reader.
    sources = {
        r["table"]["uid"]: (r["table"]["table"], [norm(v["text"]) for v in r["paragraphs"]])
        for r in json.loads(path.read_bytes())
    }
    groups = defaultdict(list)
    for q in study.read(OUT / "questions.json"):
        groups[q["document"]].append(q)
    results = []
    with (
        tempfile.TemporaryDirectory(prefix="library-typed-") as tmp,
        DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc,
    ):
        for uid, cases in groups.items():
            grid, prose = sources[uid]
            name = "finance-" + order("finance", uid)[:10] + ".md"
            table = reader.Table(grid, name, enc)
            directory = Path(tmp) / uid
            directory.mkdir()
            (directory / name).write_text("\n".join(["# Financial statement " + uid[:8], *table.lines, *prose]) + "\n")
            engine = Engine(directory, enc)
            raw = RawReader(engine)
            complete = {(r, c) for r, row in enumerate(table.grid) for c, t in enumerate(row) if t}
            table_text = f"[{name}:L2-L{len(table.lines) + 1}]\n" + "\n".join(table.lines)
            try:
                for q in cases:
                    ordered = table.rank(q["question"])
                    for cap in original.BUDGETS:
                        views = {}
                        for arm in ARMS:
                            if arm in {"ranked_rows", "typed_cells"}:
                                mask, text = table.packet(q["question"], ordered, cap, arm)
                            elif arm == "whole_else_raw":
                                mask, text = (
                                    (complete, table_text) if tokens(table_text) <= cap else views["raw_multiscale"]
                                )
                            else:
                                retrieval = raw if arm == "raw_multiscale" else engine
                                view = retrieval.packet(q["question"], arm, cap)
                                mask = {
                                    key for key in complete if original.displayed(key, table.spans, view["sources"])
                                }
                                text = view["text"]
                            views[arm] = (mask, text)
                            assert tokens(text) <= cap
                            results.append(
                                dict(
                                    id=q["id"],
                                    document=uid,
                                    arm=arm,
                                    cap=cap,
                                    tokens=tokens(text),
                                    text=text,
                                    visibleSourceCells=[list(k) for k in sorted(mask)],
                                    answer=table.solve(q["question"], mask),
                                )
                            )
            finally:
                raw.close()
                engine.close()
                table.close()
    study.write_once(OUT / "view-answers.json", results)
    study.write_once(
        OUT / "view-lock.json",
        dict(designSHA256=study.filehash(OUT / "design.json"), viewsSHA256=study.filehash(OUT / "view-answers.json")),
    )


def grade(path):
    seal()
    lock = study.read(OUT / "view-lock.json")
    assert (
        lock["viewsSHA256"] == study.filehash(OUT / "view-answers.json") and study.filehash(path) == original.SOURCE_SHA
    )
    gold = {q["id"]: q for q in study.read(PRIOR)["questions"]}
    sources = {r["table"]["uid"]: original.source_grid(r["table"]["table"])[0] for r in json.loads(path.read_bytes())}
    grades = []
    for a in study.read(OUT / "view-answers.json"):
        q = gold[a["id"]]
        operands = {tuple(k) for k in q["zeroBasedSourceCells"]}
        g = sources[q["document"]]
        h = original.heading_count(g)
        relevant = set(operands) | {(r, 0) for r, c in operands}
        cols = {c for r, c in operands} | {0}
        for r in range(h):
            valued = [c for c, v in enumerate(g[r]) if v]
            relevant.update((r, c) for c in valued if c in cols or len(valued) == 1)
        shown = {tuple(k) for k in a["visibleSourceCells"]}
        ans = a["answer"]
        assert ans is None or all(tuple(k) in shown for k in ans["cells"])
        right = bool(ans and original.amount(ans["value"]) == original.amount(q["officialAnswer"]))
        addressed = bool(ans and {tuple(k) for k in ans["cells"]} == operands)
        grades.append(
            dict(
                id=q["id"],
                document=q["document"],
                arm=a["arm"],
                cap=a["cap"],
                tokens=a["tokens"],
                operands=operands <= shown,
                operandsAndRelevantLabels=relevant <= shown,
                attempted=bool(ans),
                rightNumeric=right,
                groundedRightNumeric=right and addressed and relevant <= shown,
            )
        )
    metrics = {}
    for cap in original.BUDGETS:
        m = {}
        for arm in ARMS:
            rows = [r for r in grades if r["cap"] == cap and r["arm"] == arm]
            assert len(rows) == len(gold)
            m[arm] = dict(
                n=len(rows),
                meanSourceTokens=mean(r["tokens"] for r in rows),
                **{
                    k: sum(r[k] for r in rows)
                    for k in [
                        "operands",
                        "operandsAndRelevantLabels",
                        "attempted",
                        "rightNumeric",
                        "groundedRightNumeric",
                    ]
                },
            )
        metrics[str(cap)] = m
    study.write_once(
        OUT / "results.json", dict(lockSHA256=study.filehash(OUT / "view-lock.json"), metrics=metrics, questions=grades)
    )
    for cap, values in metrics.items():
        print(
            cap,
            {
                a: (
                    v["operandsAndRelevantLabels"],
                    v["groundedRightNumeric"],
                    v["attempted"],
                    round(v["meanSourceTokens"]),
                )
                for a, v in values.items()
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seal", "capture", "grade"])
    parser.add_argument("--input", type=Path, default=Path("/private/tmp/library-public-bench/tatqa.json"))
    args = parser.parse_args()
    if args.action == "seal":
        seal()
    elif args.action == "capture":
        capture(args.input)
    else:
        grade(args.input)
