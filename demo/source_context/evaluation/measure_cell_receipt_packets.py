"""Measure the optional citation index with identical local worksheet queries and original evidence."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import tiktoken

from fli_demo.section_mcp import encoded
from fli_demo.worksheet_cell_receipts import MODES, CellReceiptServer

STUDY = Path(__file__).resolve().parents[1]


def key_order(corpus):
    cases = []
    names = set()
    for path in sorted((corpus.parent / "provenance").glob("*.grid.json")):
        grid = json.loads(path.read_bytes())
        book = path.name.removesuffix(".grid.json")
        for ordinal, (_, label) in enumerate(grid["rowLabels"].items()):
            names.add(label)
            cols = list(grid["columnPaths"])[1:]
            # Rotate across every publication's columns without consulting questions or answers.
            col = cols[ordinal % len(cols)]
            cases.append(
                ("oneSelectedCell", "read_worksheet_cells", {"row": label, "workbooks": [book], "columns": [col]})
            )
            cases.append(("oneWorkbookRow", "read_worksheet_cells", {"row": label, "workbooks": [book]}))
    for name in sorted(names):
        cases.append(("crossWorkbookRowSearch", "search_worksheet", {"query": name}))
    return cases


def metrics(series):
    seq = sorted(series)
    return {
        "count": len(series),
        "median": round(median(seq), 3),
        "p95": round(seq[int(0.95 * (len(seq) - 1))], 3),
        "total": round(sum(seq), 3),
    }


def run(corpus):
    enc = tiktoken.get_encoding("cl100k_base")
    servers = {arm: CellReceiptServer(corpus, arm, max_calls=None) for arm in MODES}
    counters = defaultdict(list)
    checks = 0
    for i, (shape, name, args) in enumerate(key_order(corpus)):
        both = {}
        for arm in MODES if i % 2 else MODES[::-1]:
            start = perf_counter_ns()
            p = servers[arm].call(name, args)
            elapsed = (perf_counter_ns() - start) / 1e6
            data = encoded(p)
            both[arm] = p
            counters[shape, arm, "toolMilliseconds"].append(elapsed)
            counters[shape, arm, "structuredJSONBytes"].append(len(data.encode()))
            counters[shape, arm, "structuredJSONTokenProxy"].append(len(enc.encode(data, disallowed_special=())))
            counters[shape, arm, "handles"].append(sum(len(o["cells"]) for o in p.get("cellCitations", {}).values()))
        assert {k: v for k, v in both[MODES[1]].items() if k != "cellCitations"} == both[MODES[0]]
        checks += 1
    groups = {}
    for (shape, arm, metric), v in counters.items():
        groups.setdefault(shape, {}).setdefault(arm, {})[metric] = metrics(v)
    return {
        "distinctMatchedCalls": checks,
        "groups": groups,
        "tokenizer": "cl100k_base (proxy).",
        "timing": (
            "Warm single-process wall time for tool call only, one sample per distinct call per condition, "
            "alternating order. Excludes native MCP transport, model work and database operations."
        ),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, default=STUDY / "libraries/census/corpus")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    text = json.dumps(run(a.corpus), indent=2) + "\n"
    if a.output:
        a.output.write_text(text)
    print(text)
