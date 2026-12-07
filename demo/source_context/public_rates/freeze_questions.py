"""Freeze historical workbook lookup questions directly from native cells before retrieval."""

import argparse
import calendar
import hashlib
import json
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from openpyxl import load_workbook


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def month_day(value):
    if isinstance(value, date):
        return value.month, value.day
    month, day = value.strip().split()
    return list(calendar.month_name).index(month), int(day)


def season_date(fy, value):
    month, day = month_day(value)
    return date(fy - int(month >= 10), month, day)


def written(value):
    return f"{value:%B} {value.day}, {value.year}"


def freeze(base, seed):
    rng = random.Random(seed)
    rows = defaultdict(list)
    standards = {}
    md = {}
    for p in sorted((base / "originals").glob("fy*.xlsx")):
        year = int(p.stem[2:])
        book = load_workbook(p, read_only=True, data_only=True)
        md[year] = (base / "corpus" / f"fy{year}.md").read_text().splitlines()
        for i, cells in enumerate(book["Master"].values, 1):
            if i < 3:
                continue
            _, state, city, county, start, end, lodging, meals = cells[:8]
            assert isinstance(lodging, int) and isinstance(meals, int)
            first = season_date(year, start) if start else date(year - 1, 10, 1)
            last = season_date(year, end) if end else date(year, 9, 30)
            assert first <= last
            row = {"year": year, "line": i + 2, "from": first, "to": last, "lodging": lodging, "meals": meals}
            if i == 3:
                standards[year] = row
            else:
                assert state and city and county
                rows[(state.strip(), city.strip())].append(row)
        book.close()
    years = sorted(md)
    if len(years) != 3:
        raise ValueError("Use exactly three edition workbooks for this design")
    available = sorted(k for k in rows if len(k[1]) <= 45 and "/" not in k[1])
    rng.shuffle(available)
    used = set()
    questions = []

    def choose(predicate):
        for key in available:
            if key not in used and predicate(rows[key]):
                used.add(key)
                return key, rows[key]
        raise ValueError("No source group met the prespecified eligibility rule")

    def amount(r, kind):
        return ("The maximum lodging rate" if kind == "lodging" else "The meals and incidental expenses rate") + (
            f" is ${r[kind]}."
        )

    def fact(r, kind, when=None):
        return (
            (f"For {written(when)}, " + amount(r, kind)[0].lower() + amount(r, kind)[1:]) if when else amount(r, kind)
        )

    def question(category, q, details):
        key = f"G{len(questions) + 1:02d}"
        claims = []
        for j, (message, r) in enumerate(details, 1):
            evidence = []
            if r:
                yr = r["year"]
                for line in [1, 3, r["line"]]:
                    evidence.append({"file": f"fy{yr}.md", "start": line, "end": line, "quote": md[yr][line - 1]})
            claims.append({"id": f"{key}C{j}", "fact": message, "evidence": evidence})
            if not r:
                claims[-1]["abstention"] = True
        questions.append(
            {
                "id": key,
                "question": q,
                "category": category,
                "unanswerable": not any(r for _, r in details),
                "claims": claims,
            }
        )

    for i in range(4):
        yr = years[i % 3]
        key, candidates = choose(lambda rs, yr=yr: sum(r["year"] == yr for r in rs) == 1)
        row = next(r for r in candidates if r["year"] == yr)
        kind = ("lodging", "meals")[i % 2]
        measure = ("maximum lodging", "meals and incidental expenses")[i % 2]
        question(
            "direct",
            f"What {measure} rate does the FY{yr} file list for {key[1]}, {key[0]}?",
            [(amount(row, kind), row)],
        )

    for yr in years:
        key, candidates = choose(lambda rs, yr=yr: sum(r["year"] == yr for r in rs) >= 3)
        row = rng.choice([r for r in candidates if r["year"] == yr])
        when = row["from"] + (row["to"] - row["from"]) // 2
        question(
            "season_and_columns",
            f"For {key[1]}, {key[0]} on {written(when)}, give the maximum lodging rate and the M&IE rate.",
            [(amount(row, "lodging"), row), (amount(row, "meals"), row)],
        )

    def adjacent(rs, yr):
        rlist = sorted((r for r in rs if r["year"] == yr), key=lambda r: r["from"])
        return [
            (a, b)
            for a, b in zip(rlist, rlist[1:], strict=False)
            if a["to"] + timedelta(days=1) == b["from"] and a["lodging"] != b["lodging"]
        ]

    for yr in years:
        key, rs = choose(lambda rs, yr=yr: bool(adjacent(rs, yr)))
        old, new = rng.choice(adjacent(rs, yr))
        a, b = old["to"], new["from"]
        question(
            "season_boundary",
            f"I am checking the published lodging caps for {key[1]}, {key[0]}. "
            f"What is the amount on {written(a)} and on {written(b)}?",
            [(fact(old, "lodging", a), old), (fact(new, "lodging", b), new)],
        )

    for yr in years[1:]:

        def across(rs, yr=yr):
            last = [r for r in rs if r["to"] == date(yr - 1, 9, 30)]
            first = [r for r in rs if r["from"] == date(yr - 1, 10, 1)]
            return [(a, b) for a in last for b in first if a["lodging"] != b["lodging"]]

        key, rs = choose(lambda rs: bool(across(rs)))
        a, b = across(rs)[0]
        question(
            "edition_boundary",
            f"In {key[1]}, {key[0]}, what was the listed lodging maximum on {written(a['to'])}, "
            f"and what was it the next day?",
            [(fact(a, "lodging", a["to"]), a), (fact(b, "lodging", b["from"]), b)],
        )

    for yr in (years[0], years[-1]):
        row = standards[yr]
        question(
            "standard",
            f"What lodging and M&IE values are printed in the standard CONUS row for FY{yr}?",
            [(amount(row, "lodging"), row), (amount(row, "meals"), row)],
        )

    question(
        "missing",
        "From these rate files, what amount did a particular traveler actually pay for their hotel "
        "on the night of June 17, 2024?",
        [("The rate files do not establish the traveler's actual hotel payment.", None)],
    )
    question(
        "missing",
        "Do these archived tables say which hotel a worker booked on a trip to Birmingham, Alabama?",
        [("The hotel a worker actually booked is not identified in the archived tables.", None)],
    )
    out = base / "evaluation"
    out.mkdir(parents=True, exist_ok=True)
    save(out / "gold.json", questions)
    save(out / "questions.json", [{k: r[k] for k in ("id", "question")} for r in questions])
    save(
        out / "manifest.json",
        {
            "study": "Historical GSA rate workbooks",
            "documents": {p.name: sha(p) for p in sorted((base / "corpus").glob("*.md"))},
            "questionsSHA256": sha(out / "questions.json"),
            "goldSHA256": sha(out / "gold.json"),
            "categoryCounts": dict(Counter(r["category"] for r in questions)),
            "selectionSeed": seed,
            "nativeWorkbooks": {p.name: sha(p) for p in sorted((base / "originals").glob("*.xlsx"))},
            "method": "Question selection and expected values from native cells before retrieving any ranked passage.",
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--seed", type=int, default=12032026)
    options = parser.parse_args()
    freeze(options.study, options.seed)
