"""Return a header-and-row view for CSV, TSV, JSON grids, saved Markdown tables, or original TAT-QA data."""

import argparse
import csv
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

import numeric_table_opportunity as numeric
from typed_table_reader import Table

from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens


def grid_from(path, table_id):
    if path.suffix.lower() in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f, delimiter="\t" if path.suffix.lower() == ".tsv" else ","))
    if path.suffix.lower() == ".md":
        lines = path.read_text().splitlines()
        if len(lines) < 2 or not lines[0].startswith("# ") or not lines[1].startswith("| "):
            raise ValueError("The saved Markdown format starts with a title followed by the original table rows.")
        rows = []
        for line in lines[1:]:
            if not line.startswith("| ") or not line.endswith(" |"):
                break
            rows.append([c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", line[1:-1])])
        return rows
    data = json.loads(path.read_bytes())
    if table_id:
        matches = [v["table"]["table"] for v in data if v["table"]["uid"] == table_id]
        if len(matches) != 1:
            raise ValueError("Requested table identifier does not resolve uniquely.")
        data = matches[0]
    elif isinstance(data, dict):
        data = data["table"]
        if isinstance(data, dict):
            data = data["table"]
    if not isinstance(data, list) or not data or not all(isinstance(r, list) for r in data):
        raise ValueError("Expected a row array, CSV/TSV, or a TAT-QA original with --table-id.")
    return [[str(v if v is not None else "") for v in row] for row in data]


def display(path, question, cap, table_id, strategy):
    grid = grid_from(path, table_id)
    norm, _, lines = numeric.source_grid(grid)
    title = path.name if not table_id else f"Financial statement {table_id[:8]}"
    name = path.name if path.suffix.lower() == ".md" else path.name + ".md"
    if table_id:
        name = "finance-" + numeric.order("finance", table_id)[:10] + ".md"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    full = f"[{name}:L2-L{len(lines) + 1}]\n" + "\n".join(lines)
    if strategy == "table-or-rows" and tokens(full) <= cap:
        print(full)
        print(f"Whole original table. {tokens(full)}/{cap} source tokens. Input SHA-256 {digest}.", file=sys.stderr)
        return
    with DenseEncoder() as encoder:
        body = None
        if numeric.heading_count(norm):
            table = Table(grid, name, encoder)
            try:
                _, body = table.packet(question, table.rank(question), cap, "ranked_rows")
            finally:
                table.close()
            route = "ranked rows with original headers"
        if body is None or tokens(body) > cap:
            with tempfile.TemporaryDirectory(prefix="library-table-view-") as folder:
                (Path(folder) / name).write_text("\n".join(["# " + title, *lines]) + "\n")
                engine = Engine(Path(folder), encoder)
                raw = RawReader(engine)
                try:
                    body = raw.packet(question, "raw_multiscale", cap)["text"]
                finally:
                    raw.close()
                    engine.close()
            route = "ordinary short and long passages"
    assert tokens(body) <= cap
    print(body)
    print(f"{route}. {tokens(body)}/{cap} source tokens. Input SHA-256 {digest}.", file=sys.stderr)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("question")
    p.add_argument("--budget", type=int, default=160)
    p.add_argument("--table-id")
    p.add_argument("--strategy", choices=["table-or-rows", "ranked-rows"], default="table-or-rows")
    a = p.parse_args()
    if a.budget < 1:
        p.error("The source-token budget must be positive.")
    display(a.file, a.question, a.budget, a.table_id, a.strategy)
