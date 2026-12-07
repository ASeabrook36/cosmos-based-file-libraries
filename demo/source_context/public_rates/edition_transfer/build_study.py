"""Build an edition-transfer question set from four previously unused complete GSA workbooks."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

from fli_demo.native_source import load_map

HERE = Path(__file__).resolve().parent
FILES = {
    "rates21.xlsx": "FY2021_PerDiemMasterRatesFile.xlsx",
    "rates22.xlsx": "FY2022_PerDiemMasterRatesFile.xlsx",
    "zip22.xlsx": "FY2022_ZipCodeFile.xlsx",
    "zip23.xlsx": "FY2023_ZIPCodeFile_081122.xlsx",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def choose(slot, options):
    options = list(options)
    if not options:
        raise ValueError("Empty independent sampling stratum: " + slot)
    return min(options, key=lambda item: sha(("gsa-editions-1203|" + slot + "|" + str(item)).encode()))


def rows(path):
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        return {
            n: tuple("" if v is None else str(v).strip() for v in record)
            for n, record in enumerate(book.active.values, 1)
        }
    finally:
        book.close()


def build(originals, lib):
    source = {file: rows(originals / file) for file in FILES}
    indexes, lines = {}, {}
    for file in FILES:
        name = file + ".md"
        m = load_map(lib, name)
        assert m["selection"] == "complete" and m["sourceSHA256"] == sha((originals / file).read_bytes())
        indexes[file] = {
            physical + d: start + d for start, end, physical, *_ in m["ranges"] for d in range(end - start + 1)
        }
        lines[file] = (lib / "corpus" / name).read_text().splitlines()
    cases = []
    checks = []

    def fact(text, observations):
        evidence = {}
        native = []
        for file, n in observations:
            header = 2 if file.startswith("rates") and n != 1 else 1
            nums = {n, header}
            for number in sorted(nums):
                line = indexes[file][number]
                evidence[file, line] = {
                    "file": file + ".md",
                    "start": line,
                    "end": line,
                    "quote": lines[file][line - 1],
                }
            native.append({"file": file, "physicalRow": n, "cells": list(source[file][n])})
        checks.append({"fact": text, "nativeRows": native})
        return {"fact": text, "evidence": list(evidence.values())}

    def case(id, category, question, claims, negative=False):
        for i, c in enumerate(claims, 1):
            c["id"] = f"{id}C{i}"
        cases.append({"id": id, "category": category, "question": question, "unanswerable": negative, "claims": claims})

    all_rates = {}
    for y in (21, 22):
        grouped = defaultdict(list)
        for n, r in source[f"rates{y}.xlsx"].items():
            if n > 3 and r[1] and r[2]:
                grouped[(r[2], r[1])].append((n, r))
        all_rates[y] = grouped

    def ordinary(y, key):
        rs = all_rates[y][key]
        return len(rs) == 1 and not rs[0][1][4] and not rs[0][1][5]

    def simple(k):
        return k[0].replace(" ", "").isalpha() and len(k[1]) == 2

    a = choose("annual_city", (k for k in all_rates[21] if simple(k) and ordinary(21, k)))
    name, st = a
    n, r = all_rates[21][a][0]
    case(
        "E01",
        "city",
        f"For {name}, {st}, how much lodging does the FY2021 master table allow for a January night?",
        [fact(f"The FY2021 lodging rate for {name}, {st}, is {r[6]} dollars.", [("rates21.xlsx", n)])],
    )
    b = choose(
        "boundary",
        (
            k
            for k, rs in all_rates[22].items()
            if simple(k)
            and k != a
            and len(rs) in (2, 3)
            and len({r[6] for _, r in rs}) == len(rs)
            and all(r[4] and r[5] for _, r in rs)
        ),
    )
    name, st = b
    n, r = choose("boundary_segment", [(n, r) for n, r in all_rates[22][b]])
    case(
        "E02",
        "boundary",
        f"I'm checking the FY2022 master for {name}, {st}. Which lodging rate begins {r[4]}, "
        "and on what date does that rate's season end?",
        [
            fact(
                f"The period beginning {r[4]} has a lodging rate of {r[6]} dollars and ends {r[5]}.",
                [("rates22.xlsx", n)],
            )
        ],
    )
    c = choose(
        "revised_meals",
        (
            k
            for k in all_rates[21].keys() & all_rates[22].keys()
            if simple(k)
            and k not in {a, b}
            and ordinary(21, k)
            and ordinary(22, k)
            and all_rates[21][k][0][1][7] != all_rates[22][k][0][1][7]
        ),
    )
    name, st = c
    qs = []
    for y in (21, 22):
        n, r = all_rates[y][c][0]
        qs.append(fact(f"In FY20{y} the M&IE amount is {r[7]} dollars for {name}, {st}.", [(f"rates{y}.xlsx", n)]))
    case(
        "E03",
        "revised_city",
        f"Compare the two master schedules for {name}, {st}. Give the FY2021 and FY2022 M&IE amounts separately.",
        qs,
    )
    states = defaultdict(list)
    for k in all_rates[22]:
        if simple(k) and ordinary(22, k):
            states[k[0]].append(k[1])
    twin = choose(
        "same_city",
        (
            name
            for name, ss in states.items()
            if len(ss) == 2 and len({all_rates[22][name, st][0][1][6] for st in ss}) == 2
        ),
    )
    qs = []
    for state in sorted(states[twin]):
        n, r = all_rates[22][twin, state][0]
        qs.append(fact(f"For {twin} in {state}, FY2022 lodging is {r[6]} dollars.", [("rates22.xlsx", n)]))
    case(
        "E04",
        "same_name",
        f"The FY2022 master has more than one destination named {twin}. "
        "Which state and January lodging amount does each entry give?",
        qs,
    )
    ziprows = {}
    for y in (22, 23):
        groups = defaultdict(list)
        for n, r in source[f"zip{y}.xlsx"].items():
            if n > 1:
                assert len(r) >= 20 and r[6] == str(2000 + y)
                groups[r[5]].append((n, r))
        ziprows[y] = groups

    def one(y, k):
        return len(ziprows[y][k]) == 1

    postal = choose(
        "leading_zero",
        (
            k
            for k, rs in ziprows[22].items()
            if len(k) == 5 and k.startswith("0") and one(22, k) and rs[0][1][1] != "Standard Rate"
        ),
    )
    n, r = ziprows[22][postal][0]
    case(
        "E05",
        "separated_key",
        f"In the FY2022 ZIP workbook, what Meals amount is on the original line for {postal}?",
        [fact(f"The FY2022 Meals cell for {postal} is {r[19]} dollars.", [("zip22.xlsx", n)])],
    )
    dup = choose(
        "competing_zip",
        (
            k
            for k, rs in ziprows[23].items()
            if len(k) == 5 and len(rs) == 2 and len({r[15] for _, r in rs}) == 2 and len({r[1] for _, r in rs}) == 2
        ),
    )
    qs = [
        fact(f"{r[1]} lists June lodging of {r[15]} dollars for {dup} in FY2023.", [("zip23.xlsx", n)])
        for n, r in ziprows[23][dup]
    ]
    case(
        "E06",
        "competing_zip",
        "Using the FY2023 ZIP sheet, list all the destination names and June lodging amounts "
        f"it associates with {dup}.",
        qs,
    )
    revised = choose(
        "cross_year_zip",
        (
            k
            for k in ziprows[22].keys() & ziprows[23].keys()
            if k not in {postal, dup}
            and len(k) == 5
            and one(22, k)
            and one(23, k)
            and ziprows[22][k][0][1][15] != ziprows[23][k][0][1][15]
        ),
    )
    qs = []
    for y in (22, 23):
        n, r = ziprows[y][revised][0]
        qs.append(
            fact(f"June lodging in the FY20{y} ZIP file for {revised} is {r[15]} dollars.", [(f"zip{y}.xlsx", n)])
        )
    case(
        "E07",
        "two_zip_editions",
        f"What June lodging figure does each ZIP file show for {revised}? Please label FY2022 and FY2023.",
        qs,
    )
    direct = choose(
        "direct_zip",
        (k for k, rs in ziprows[23].items() if k not in {postal, dup, revised} and len(k) == 5 and one(23, k)),
    )
    n, r = ziprows[23][direct][0]
    case(
        "E08",
        "direct_control",
        f"What is the October lodging amount for ZIP {direct} in FY2023?",
        [fact(f"The October amount in FY2023 is {r[7]} dollars for ZIP {direct}.", [("zip23.xlsx", n)])],
    )
    voucher = choose("voucher", (k for k in ziprows[22] if len(k) == 5 and k not in {postal, dup, revised, direct}))
    case(
        "E09",
        "other_numeric_role",
        f"My FY2022 reimbursement voucher number is {voucher}. The ZIP and destination were left empty. "
        "Can this library determine the voucher holder's lodging locality from the number?",
        [
            {
                "fact": (
                    "The number is a voucher identifier. These workbooks contain no voucher-to-destination "
                    "mapping, so the lodging locality cannot be determined."
                ),
                "evidence": [],
                "abstention": True,
            }
        ],
        True,
    )
    case(
        "E10",
        "missing_field",
        f"Using the FY2022 master table, what hotel occupancy-tax percentage is listed for {name}, {st}?",
        [
            {
                "fact": (
                    "The master lists lodging and M&IE amounts and has no hotel occupancy-tax percentage field. "
                    "The requested percentage is unavailable."
                ),
                "evidence": [],
                "abstention": True,
            }
        ],
        True,
    )
    assert all("tax" not in v.casefold() for v in source["rates22.xlsx"][2]) and all(
        "voucher" not in str(source[f][1 if f.startswith("zip") else 2]).lower() for f in FILES
    )
    case(
        "E11",
        "title_date",
        "What effective date is printed in the title of the FY2022 master schedule?",
        [fact("The FY2022 master is effective October 1, 2021.", [("rates22.xlsx", 1)])],
    )
    amb = choose(
        "unprovided_month",
        (
            k
            for k, rs in all_rates[21].items()
            if simple(k)
            and k not in {a, b, c}
            and len(rs) == 2
            and len({r[6] for _, r in rs}) == 2
            and all(r[4] and r[5] for _, r in rs)
        ),
    )
    town, state = amb
    qs = [
        fact(f"The {r[4]} through {r[5]} FY2021 period has a lodging amount of {r[6]} dollars.", [("rates21.xlsx", n)])
        for n, r in all_rates[21][amb]
    ]
    case(
        "E12",
        "missing_month",
        f"Travel to {town}, {state}, is scheduled sometime in FY2021. Without a month, can I pick one lodging amount? "
        "Give the printed amounts and periods.",
        qs,
    )
    return cases, checks


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--originals", required=True, type=Path)
    ap.add_argument("--library", required=True, type=Path)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    cases, checks = build(args.originals, args.library)

    def emit(name, obj):
        target = HERE / name
        data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
        if args.verify or target.exists():
            if target.read_bytes() != data:
                raise ValueError("Frozen study differs: " + name)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return sha(data)

    sources = {
        f: {
            "url": "https://www.gsa.gov/system/files/" + src,
            "bytes": (args.originals / f).stat().st_size,
            "sha256": sha((args.originals / f).read_bytes()),
        }
        for f, src in FILES.items()
    }
    emit("provenance/originals.json", sources)
    emit("provenance/native-targets.json", checks)
    q = emit("evaluation/questions.json", [{"id": r["id"], "question": r["question"]} for r in cases])
    g = emit("evaluation/gold.json", cases)
    manifest = {
        "study": "Independent four-workbook GSA edition transfer",
        "documents": {p.name: sha(p.read_bytes()) for p in sorted((args.library / "corpus").glob("*.md"))},
        "questionsSHA256": q,
        "goldSHA256": g,
        "caseGeneratorSHA256": sha(Path(__file__).read_bytes()),
        "originals": sources,
        "questions": len(cases),
        "positiveFacts": len(checks),
        "trueAbsences": sum(c["unanswerable"] for c in cases),
    }
    print(emit("evaluation/manifest.json", manifest))


if __name__ == "__main__":
    main()
