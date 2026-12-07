"""Project every original upstream record and build a reproducible blind benchmark without invoking a reader."""

import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def make(family, original, delim, partition, fields, labels, title, note):
    root = ROOT / family
    with (root / "upstream" / original).open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=delim))
    documents = defaultdict(list)
    anchors = []
    header = "| " + " | ".join(labels) + " |"
    for row in rows:
        doc = row[partition].lower().replace(" ", "-") + ".md"
        line = "| " + " | ".join(row[k] for k in fields) + " |"
        documents[doc].append(line)
        anchors.append({"row": row, "document": doc, "line": line, "header": header, "note": note})
    for doc, lines in documents.items():
        heading = doc[:-3].replace("-", " ").title()
        (root / "originals" / doc).write_text(
            f"# {title} — {heading}\n\n{note}\n\n{header}\n| "
            + " | ".join("---" for _ in fields)
            + " |\n"
            + "\n".join(lines)
            + "\n"
        )
    return anchors


def evidence(a, key):
    return {"document": a["document"], "quote": a[key]}


def fact(value, *records):
    return {"text": value, "evidence": [evidence(records[0], "header"), *(evidence(a, "line") for a in records)]}


def item(qid, question, *facts):
    return dict(id=qid, question=question, answer=" ".join(f["text"] for f in facts), facts=facts)


def gapminder():
    rows = make(
        "gapminder",
        "gapminder.tsv",
        "\t",
        "continent",
        ["country", "continent", "year", "lifeExp", "pop", "gdpPercap"],
        [
            "Country",
            "Continent",
            "Year",
            "Life expectancy at birth (years)",
            "Population",
            "GDP per capita (inflation-adjusted US dollars)",
        ],
        "Gapminder historical observations",
        "Coverage: every fifth year from 1952 through 2007, inclusive.",
    )
    assert len(rows) == 1704
    index = {(r["row"]["country"], int(r["row"]["year"])): r for r in rows}
    assert len(index) == len(rows)

    def get(c, y, field):
        r = index[c, y]
        name, unit = {
            "pop": ("Population", ""),
            "lifeExp": ("Life expectancy at birth", " years"),
            "gdpPercap": ("GDP per capita", " inflation-adjusted US dollars"),
        }[field]
        return fact(f"{name} for {c} in {y} was {r['row'][field]}{unit}.", r)

    a, b = index["Kenya", 1982], index["Kenya", 1997]
    gain = int(b["row"]["pop"]) - int(a["row"]["pop"])
    a2, b2 = index["Japan", 2007], index["Sweden", 2007]
    diff = Decimal(a2["row"]["lifeExp"]) - Decimal(b2["row"]["lifeExp"])
    mexico_gdp = round(Decimal(index["Mexico", 1977]["row"]["gdpPercap"]))
    queries = [
        item("G01", "What population is recorded for Botswana in 1987?", get("Botswana", 1987, "pop")),
        item(
            "G02",
            "For Country = Albania and Year = 1962, give life expectancy at birth and population.",
            get("Albania", 1962, "lifeExp"),
            get("Albania", 1962, "pop"),
        ),
        item(
            "G03",
            "How much did Kenya’s population increase between 1982 and 1997?",
            fact(f"The population increased by {gain} people.", a, b),
        ),
        item(
            "G04",
            "In the 2007 observations, which had the longer life expectancy at birth, Japan or "
            "Sweden, and by how much?",
            fact(f"Japan by {diff} years.", a2, b2),
        ),
        item(
            "G05",
            "The country is Mexico. What was its per-person GDP in 1977? Round to the nearest dollar.",
            fact(
                f"GDP per capita was about {mexico_gdp} inflation-adjusted US dollars.",
                index["Mexico", 1977],
            ),
        ),
        item(
            "G06",
            "I need the 1992 population of Rwanda and that of Burundi in the same year.",
            get("Rwanda", 1992, "pop"),
            get("Burundi", 1992, "pop"),
        ),
        item(
            "G07",
            "Country: New Zealand. Year: 1952. What life expectancy at birth is printed?",
            get("New Zealand", 1952, "lifeExp"),
        ),
        item(
            "G08",
            "What population does the series give for Ghana in 2003, and why?",
            {
                "text": "No 2003 observation. The series records every fifth year from 1952 through 2007.",
                "evidence": [evidence(index["Ghana", 2002], "note")],
            },
        ),
        item(
            "G09",
            "For Portugal in 1982, does this table report median age? Identify the limitation.",
            {"text": "The table has no median-age field.", "evidence": [evidence(index["Portugal", 1982], "header")]},
        ),
        item(
            "G10",
            "Which population is listed for Austria in 1957 and which for Australia that year?",
            get("Austria", 1957, "pop"),
            get("Australia", 1957, "pop"),
        ),
    ]
    save(ROOT / "gapminder" / "gold.json", queries)


def mileage():
    rows = make(
        "mileage",
        "mpg.csv",
        ",",
        "manufacturer",
        ["manufacturer", "model", "displ", "year", "cyl", "trans", "drv", "cty", "hwy", "fl", "class"],
        [
            "Manufacturer",
            "Model",
            "Displacement (litres)",
            "Year",
            "Cylinders",
            "Transmission",
            "Drive",
            "City mpg",
            "Highway mpg",
            "Fuel code",
            "Class",
        ],
        "EPA fuel economy sample",
        "This dataset contains vehicle configurations for model years 1999 and 2008.",
    )
    assert len(rows) == 234
    index = {int(a["row"]["rownames"]): a for a in rows}

    def pair(i):
        a = index[i]
        r = a["row"]
        return fact(f"{r['cty']} city mpg and {r['hwy']} highway mpg.", a)

    queries = [
        item(
            "M01",
            "What city and highway mileage are listed for the 1999 Chevrolet Corvette with the "
            "5.7-litre engine and manual(m6) transmission?",
            pair(24),
        ),
        item(
            "M02",
            "For model = sonata, year = 2008, displacement 2.4 litres and transmission = "
            "manual(m5), give city and highway mpg.",
            pair(112),
        ),
        item(
            "M03",
            "How much more highway mileage does the 1999 1.9-litre New Beetle get with manual(m5) than with auto(l4)?",
            fact("The manual gets 3 more highway mpg (44 versus 41).", index[222], index[223]),
        ),
        item(
            "M04",
            "Does specifying the 2008 Subaru forester awd, 2.5 litres and manual(m5), uniquely "
            "determine highway mpg? Give the listed possibilities and their fuel codes.",
            fact("No. Fuel code r has 27 highway mpg.", index[162]),
            fact("Fuel code p has 25 highway mpg.", index[163]),
        ),
        item("M05", "Which two city/highway mpg numbers are printed for the 2008 Range Rover, 4.2 litres?", pair(132)),
        item(
            "M06",
            "Compare highway mpg for the 1999 Toyota Corolla, 1.8 litres, with auto(l3) and auto(l4).",
            fact("The auto(l3) is 30 highway mpg.", index[194]),
            fact("The auto(l4) is 33 highway mpg.", index[195]),
        ),
        item(
            "M07",
            "Model: tiburon. Year: 1999. Displacement: 2 litres. Transmission: manual(m5). What "
            "city and highway mpg does Hyundai list in this sample?",
            pair(117),
        ),
        item(
            "M08",
            "Does the sample give the battery capacity in kWh for the 2008 Sonata?",
            {"text": "No battery capacity (kWh) field is provided.", "evidence": [evidence(index[112], "header")]},
        ),
        item(
            "M09",
            "What highway mpg is in the sample for a model-year 2004 Ford Mustang?",
            {
                "text": "The dataset covers the 1999 and 2008 model years only, so no 2004 Mustang rating is supplied.",
                "evidence": [evidence(index[92], "note")],
            },
        ),
        item(
            "M10",
            "What city and highway ratings are listed for the 1999 Jeep Grand Cherokee 4WD with "
            "a 4-litre engine and auto(l4)?",
            pair(125),
        ),
    ]
    save(ROOT / "mileage" / "gold.json", queries)


if __name__ == "__main__":
    gapminder()
    mileage()
    paths = [p for p in ROOT.rglob("*") if p.is_file() and p.name != "lock.json" and "__pycache__" not in p.parts]
    save(
        ROOT / "lock.json",
        {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)},
    )
