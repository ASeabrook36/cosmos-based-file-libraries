"""Verify every candidate and competing original row using raw GSA exchange cells and the frozen key."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from lxml import etree
from openpyxl.utils import get_column_letter

from fli_demo.native_source import import_library, load_map
from fli_demo.native_source_audit import audit, verify

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def groups(path, wanted):
    """Independent raw OOXML scan: group all matching original rows per ZIP."""
    by_zip = defaultdict(list)
    all_groups = defaultdict(list)
    with ZipFile(path) as package:
        shared = etree.fromstring(package.read("xl/sharedStrings.xml"))
        strings = ["".join(n.text or "" for n in item.iter(NS + "t")) for item in shared.iter(NS + "si")]
        with package.open("xl/worksheets/sheet1.xml") as stream:
            for _, row in etree.iterparse(stream, events=("end",), tag=NS + "row"):
                n = int(row.get("r"))
                values = {}
                for c in row.iterchildren(NS + "c"):
                    name = re.match(r"[A-Z]+", c.get("r")).group()
                    content = c.findtext(NS + "v")
                    values[name] = strings[int(content)] if c.get("t") == "s" and content else content or ""
                if n == 1:
                    header = values
                else:
                    zipcode = values["F"]
                    amounts = tuple(values[get_column_letter(i)] for i in range(8, 21))
                    all_groups[zipcode].append(amounts)
                    if zipcode in wanted:
                        record = {h: values.get(col, "") for col, h in header.items()}
                        by_zip[zipcode].append((n, record))
                row.clear()
                while row.getprevious() is not None:
                    del row.getparent()[0]
    duplicate = {k: v for k, v in all_groups.items() if len(v) > 1}
    conflicting = sum(len(set(group)) > 1 for group in duplicate.values())
    counts = {
        "rows": sum(len(v) for v in all_groups.values()),
        "uniqueZIPs": len(all_groups),
        "multipleRows": len(duplicate),
        "numericConflictZIPs": conflicting,
        "mealsConflictZIPs": sum(len({r[-1] for r in g}) > 1 for g in duplicate.values()),
        "monthConflictZIPs": [sum(len({r[i] for r in g}) > 1 for g in duplicate.values()) for i in range(12)],
        "multipleRowsButSameAmounts": len(duplicate) - conflicting,
        "maxCandidateRows": max(len(v) for v in all_groups.values()),
    }
    return by_zip, counts


def answers(oracle, full):
    year = oracle["year"]
    group = full[year][oracle["zip"]]
    kind, field = oracle["kind"], oracle["field"]
    if kind == "qualified":
        group = [(i, r) for i, r in group if r[oracle["qualifier"]] == oracle["value"]]
        verify(len(group) == 1, "Printed qualifier does not resolve uniquely")
    elif kind == "single":
        verify(len(group) == 1, "Control ZIP has additional rows")
    if kind == "by_name":
        names = {}
        for i, r in group:
            name = r["Name"]
            names.setdefault(name, []).append((i, r[field]))
        return [(name, {Decimal(v) for _, v in pair}, {i for i, _ in pair}) for name, pair in names.items()]
    nums = {Decimal(r[field]) for _, r in group}
    if kind == "shared":
        verify(len(group) > 1 and len(nums) == 1, "Requested field does not agree across a real duplicate")
    return [(None, nums, {i for i, _ in group})]


def replay(originals):
    native = read(HERE / "native-key.json")
    gold = read(STUDY / "evaluation/gold.json")
    manifest = read(STUDY / "evaluation/manifest.json")
    verify(sha(STUDY / "evaluation/gold.json") == manifest["goldSHA256"], "Gold changed")
    verify(sha(STUDY / "evaluation/questions.json") == manifest["questionsSHA256"], "Questions changed")
    chosen = set(read(HERE / "sampling-receipt.json")["selectedZIPs"])
    selection = read(HERE / "selection.json")
    census = read(HERE / "complete-multiplicity.json")
    full = {}
    with tempfile.TemporaryDirectory() as tmp:
        aliases = Path(tmp) / "originals"
        aliases.mkdir()
        for name, source in read(HERE / "sources.json")["files"].items():
            path = originals / name
            year = int(name[3:5])
            verify(sha(path) == source["sha256"], "Wrong GSA source bytes: " + name)
            full[year], counts = groups(path, chosen)
            verify(counts == census[str(year)], "Full ZIP census differs")
            submitted = {r for r, _ in sum(full[year].values(), [])}
            verify(
                set(full[year]) == chosen and submitted == set(next(iter(selection[name].values()))),
                "The selection must include all physical source rows for every retained ZIP",
            )
            shutil.copyfile(path, aliases / name)
        audited = audit(aliases, STUDY)
        verify(audited == read(HERE / "audit.json"), "Cell audit differs")
        path = Path(tmp) / "replay"
        import_library(aliases, path, selection)
        for name, value in manifest["documents"].items():
            verify(
                sha(path / "corpus" / name) == value and sha(STUDY / "corpus" / name) == value, "Snapshot bytes differ"
            )
            verify(load_map(path, name) == load_map(STUDY, name), "Native coordinates differ")
    seen = Counter()
    for q, r in zip(native, gold, strict=True):
        verify(q["id"] == r["id"] and q["question"] == r["question"], "Question binding differs")
        specs = q["oracle"] if isinstance(q["oracle"], list) else [q["oracle"]]
        expected = [(s, *v) for s in specs for v in answers(s, full)]
        for (s, name, values, all_rows), c, mc in zip(expected, r["claims"], q["claims"], strict=True):
            verify(q["id"] in c["id"] and mc["fact"] == c["fact"], "Claim binding differs")
            nums = [Decimal(x) for x in re.findall(r"\$(\d+(?:\.\d+)?)", c["fact"])]
            verify(set(nums) == values and len(nums) == len(values), "Required distinct dollar values differ")
            if name is not None:
                verify(name in c["fact"], "Bound destination name missing")
            seen_rows = set()
            for coord, ev in zip(mc["coordinates"], c["evidence"], strict=True):
                source = f"zip{s['year']}.xlsx"
                verify(coord["file"] == source and ev["file"] == source + ".md", "Wrong edition in evidence")
                idx = coord["column"]
                with (STUDY / "corpus" / ev["file"]).open() as stream:
                    lines = stream.read().splitlines()
                verify(ev["start"] == ev["end"] and ev["quote"] == lines[ev["start"] - 1], "Quote differs")
                m = load_map(STUDY, ev["file"])
                ranges = [v for v in m["ranges"] if v[0] <= ev["start"] <= v[1] and v[3] <= idx <= v[4]]
                verify(
                    len(ranges) == 1 and ranges[0][2] + ev["start"] - ranges[0][0] == coord["row"], "Excel row differs"
                )
                if coord["row"] > 1:
                    seen_rows.add(coord["row"])
                seen["exactSpans"] += 1
            verify(seen_rows == all_rows, "Missing competing native rows or extra evidence rows")
            seen["facts"] += 1
        seen["questions"] += 1
    return dict(seen) | {"editions": 2, "retainedZIPs": len(chosen), "publicSHA256": manifest["documents"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--originals", required=True, type=Path, help="Directory containing pinned zip26.xlsx and zip27.xlsx"
    )
    print(json.dumps(replay(parser.parse_args().originals), indent=2))
