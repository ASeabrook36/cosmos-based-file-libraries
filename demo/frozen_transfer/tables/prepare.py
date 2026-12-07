"""Render the five complete SciPy CODATA source tables as pipe tables.

Pass the scipy/constants/_codata.py file from the pinned distribution as the sole argument.
"""

import ast
import hashlib
import json
import sys
from pathlib import Path


def build(source, destination):
    raw = source.read_bytes()
    expected = "998eed721f0c84b23385c4a4e5436a79a0b6a4a3caf212e28b8fa9a440bc5c58"
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Unrecognized source. Use the SciPy file identified in provenance.json.")
    vars_by_name = {
        item.targets[0].id: item.value
        for item in ast.parse(raw).body
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name)
    }
    results = []
    for year in [2006, 2010, 2014, 2018, 2022]:
        raw_rows = ast.literal_eval(vars_by_name[f"txt{year}"]).splitlines()
        first, second, third = (55, 77, 99) if year <= 2014 else (60, 85, 110)
        lines = [f"# CODATA {year}", "", "| Quantity | Value | Uncertainty | Unit |", "| --- | --- | --- | --- |"]
        for line in raw_rows:
            # One 2006 uncertainty overflows the printed field by a character.
            # Keep a numeric token intact when the nominal position cuts it in two.
            cuts = []
            for nominal in (first, second, third):
                cut = nominal
                while cut < len(line) and not line[cut - 1].isspace() and not line[cut].isspace():
                    cut += 1
                cuts.append(cut)
            a, b, c = cuts
            fields = [line[:a], line[a:b], line[b:c], line[c:]]
            if "|" in line:
                raise ValueError("Pipe in source field")
            lines.append("| " + " | ".join(field.strip() for field in fields) + " |")
        path = destination / f"codata-{year}.md"
        data = ("\n".join(lines) + "\n").encode()
        path.write_bytes(data)
        results.append(dict(file=path.name, data_rows=len(raw_rows), sha256=hashlib.sha256(data).hexdigest()))
    return results


if __name__ == "__main__":
    print(json.dumps(build(Path(sys.argv[1]), Path(__file__).parent / "originals"), indent=2))
