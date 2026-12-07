"""Bound the room for typed cell subtraction using original TAT-QA derivations and strong source text readers."""

import argparse
import json
import re
import tempfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

import study

from demo.library_transfer.public_panel.prepare import norm, order
from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens

SOURCE_SHA = "8da095a819af6db3c14877c6df2d4d29960e41d1a63dd1fa853507bd2a616af5"
NUMBER = r"[+−-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)%?"
SUBTRACT = re.compile(rf"\s*({NUMBER})\s*[-−]\s*({NUMBER})\s*")
BUDGETS = (160, 300, 900)


def amount(raw):
    s = norm(raw).replace("−", "-").replace(",", "").strip()
    s = re.sub(r"^[£$€]\s*", "", s)
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)%?", s):
        return None
    try:
        return Decimal(s.removesuffix("%"))
    except InvalidOperation:
        return None


def source_grid(raw):
    grid = [[norm(c) for c in row] for row in raw]
    spans = {}
    physical = []
    for r, row in enumerate(grid):
        line = "| "
        for c, cell in enumerate(row):
            b = len(line)
            line += cell
            spans[r, c] = (r + 2, b, len(line))
            line += " | " if c < len(row) - 1 else " |"
        physical.append(line)
    return grid, spans, physical


def heading_count(grid):
    for i, row in enumerate(grid):
        # Require a label and a non-year numeric body value. Keep full original heading rows,
        # since the raw TAT-QA grid does not encode the layout of merged header cells.
        values = [amount(v) for v in row[1:]]
        if row and row[0] and amount(row[0]) is None and any(x is not None and not 1900 <= x <= 2100 for x in values):
            return i
    return None


def exact_key(q, grid, headings):
    formula = SUBTRACT.fullmatch(str(q["derivation"]))
    if not formula:
        return "otherFormula", None
    a, b = [amount(s) for s in formula.groups()]
    if a == b or a - b != amount(q["answer"]):
        return "duplicateOperandOrUnreproducedAnswer", None
    if headings is None or headings == 0:
        return "uncertainHeaders", None
    coords = {}
    for value in [a, b]:
        hits = [(r, c) for r, row in enumerate(grid) for c, v in enumerate(row) if amount(v) == value]
        if len(hits) != 1:
            return "absentOrRepeatedNumericCell", None
        r, c = hits[0]
        if r < headings or c == 0 or not grid[r][0]:
            return "uncertainDataAddress", None
        coords[value] = (r, c)
    return "scorable", (coords[a], coords[b])


def displayed(coords, spans, visible):
    line, lo, hi = spans[coords]
    intervals = sorted((s["start_char"], s["end_char"]) for s in visible if s["start_line"] == line)
    stop = lo
    for a, b in intervals:
        if a <= stop:
            stop = max(stop, b)
    return stop >= hi


def run(path):
    assert study.filehash(path) == SOURCE_SHA
    data = json.loads(path.read_bytes())
    out = study.root_for("numeric-table-opportunity")
    prior = {p.name for p in study.RECORDS.glob("**/corpus/finance-*.md")}
    viewed = {x["table"]["uid"] for x in data[:2]}
    counts = Counter()
    scored = []
    with (
        tempfile.TemporaryDirectory(prefix="library-tatqa-") as tmp,
        DenseEncoder(Path(tmp) / "embeddings.sqlite") as enc,
    ):
        for source in data:
            uid = source["table"]["uid"]
            name = "finance-" + order("finance", uid)[:10] + ".md"
            grid, spans, lines = source_grid(source["table"]["table"])
            head = heading_count(grid)
            keys = []
            for q in source["questions"]:
                if q["answer_type"] != "arithmetic" or q["answer_from"] != "table":
                    continue
                counts["allOriginalTableArithmetic"] += 1
                if not SUBTRACT.fullmatch(str(q["derivation"])):
                    continue
                counts["originalDirectSubtraction"] += 1
                if name in prior or uid in viewed:
                    counts["previouslySeenFileOrDebugExample"] += 1
                    continue
                category, key = exact_key(q, grid, head)
                counts[category] += 1
                if key:
                    keys.append((q, key))
            if not keys:
                continue
            folder = Path(tmp) / uid
            folder.mkdir()
            file = folder / name
            file.write_text(
                "\n".join(
                    ["# Financial statement " + uid[:8], *lines, *[norm(v["text"]) for v in source["paragraphs"]]]
                )
                + "\n"
            )
            engine = Engine(folder, enc)
            raw = RawReader(engine)
            try:
                for q, key in keys:
                    proof = set(key)
                    proof.update((r, 0) for r, _ in key)
                    # Only published text counts. All nonempty heading cells are required by the conservative
                    # certificate (including unrelated columns on a multi-level heading).
                    proof.update((r, c) for r in range(head) for c, v in enumerate(grid[r]) if v)
                    whole_table = f"[{name}:L2-L{len(lines) + 1}]\n" + "\n".join(lines)
                    exact_lines = sorted({r for r, c in proof})
                    minimum = "\n".join(f"[{name}:L{r + 2}] {lines[r]}" for r in exact_lines)
                    results = []
                    for cap in BUDGETS:
                        for arm in ("flat", "nearby", "raw_multiscale"):
                            method = raw if arm == "raw_multiscale" else engine
                            v = method.packet(q["question"], arm, cap)
                            assert v["tokens"] <= cap
                            view = v["sources"]
                            results.append(
                                dict(
                                    arm=arm,
                                    cap=cap,
                                    actualTokens=v["tokens"],
                                    operands=all(displayed(k, spans, view) for k in key),
                                    operandsAndLabels=all(displayed(k, spans, view) for k in proof),
                                )
                            )
                    scored.append(
                        dict(
                            id=q["uid"],
                            document=uid,
                            question=q["question"],
                            officialFormula=q["derivation"],
                            officialAnswer=q["answer"],
                            officialScale=q["scale"],
                            zeroBasedSourceCells=key,
                            sameRow=key[0][0] == key[1][0],
                            sameColumn=key[0][1] == key[1][1],
                            completeTableTokens=tokens(whole_table),
                            exactHeaderAndOperandRowTokens=tokens(minimum),
                            queries=results,
                        )
                    )
            finally:
                raw.close()
                engine.close()
    summary = {}
    for cap in BUDGETS:
        row = dict(
            completeTableFits=sum(s["completeTableTokens"] <= cap for s in scored),
            oracleWholeOperandAndHeadingRowsFit=sum(s["exactHeaderAndOperandRowTokens"] <= cap for s in scored),
        )
        for arm in ("flat", "nearby", "raw_multiscale"):
            matched = [v for s in scored for v in s["queries"] if v["cap"] == cap and v["arm"] == arm]
            row[arm] = {k: sum(z[k] for z in matched) for k in ["operands", "operandsAndLabels"]}
        summary[str(cap)] = row
    artifact = dict(
        sourceSHA256=SOURCE_SHA,
        codeSHA256=study.filehash(Path(__file__)),
        sourceDocuments=len(data),
        humanQuestions=sum(len(x["questions"]) for x in data),
        counts=counts,
        excludedPriorFileNames=sorted(prior),
        excludedInspectedDebugTables=sorted(viewed),
        scorableQuestions=len(scored),
        scorableDocuments=len({s["document"] for s in scored}),
        sameRow=sum(s["sameRow"] for s in scored),
        sameColumn=sum(s["sameColumn"] for s in scored),
        gridIndices="0-based row and column. Markdown line is row+2.",
        conditions="Every method searches the same known source file using the original question. "
        "Both operands must match unique original cells and reproduce the publisher's answer exactly. "
        "Heading+label requires both row labels and the entire inferred original header region. "
        "The oracle selects addresses from the publisher derivation to measure room for improvement. "
        "All arms can perform ordinary arithmetic. No native answer model was used.",
        results=summary,
        questions=scored,
    )
    study.write_once(out / "source-opportunity.json", artifact)
    print(counts, artifact["scorableDocuments"], summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    run(p.parse_args().input)
