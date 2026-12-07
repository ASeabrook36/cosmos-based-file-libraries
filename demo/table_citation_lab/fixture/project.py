"""Rebuild the two search libraries from checksummed upstream CSV snapshots."""

from __future__ import annotations

import calendar
import csv
import gzip
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOAA = ROOT / "noaa"
PALMER = ROOT / "palmer"
STATIONS = {
    "USW00013874": ("atlanta-hartsfield", "Atlanta Hartsfield International Airport, Georgia"),
    "USW00014739": ("boston-logan", "Boston Logan International Airport, Massachusetts"),
    "USW00014764": ("portland-maine", "Portland International Jetport, Maine"),
    "USW00023234": ("san-francisco-airport", "San Francisco International Airport, California"),
    "USW00023272": ("san-francisco-downtown", "San Francisco Downtown, California"),
    "USW00024229": ("portland-oregon", "Portland International Airport, Oregon"),
    "USW00094728": ("central-park", "New York Central Park Tower, New York"),
    "USW00094789": ("new-york-jfk", "New York JFK International Airport, New York"),
    "USW00094846": ("chicago-ohare", "Chicago O'Hare International Airport, Illinois"),
}
MEASURES = {
    "MLY-TAVG-NORMAL": "Mean temperature (°F)",
    "MLY-TMAX-NORMAL": "Mean daily maximum temperature (°F)",
    "MLY-TMIN-NORMAL": "Mean daily minimum temperature (°F)",
    "MLY-PRCP-NORMAL": "Normal precipitation total (in)",
    "MLY-SNOW-NORMAL": "Normal snowfall total (in)",
}


def read_csv(path):
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def table_row(cells):
    if any("\n" in cell or "\r" in cell or "|" in cell for cell in cells):
        raise ValueError("A source field cannot be represented as a single literal pipe-table cell")
    return "| " + " | ".join(cells) + " |"


def write_table(path, title, fields, rows):
    lines = ["# " + title, "", table_row(fields), table_row(["---"] * len(fields)), *map(table_row, rows)]
    path.write_text("\n".join(lines) + "\n")


def project():
    for station, (slug, name) in STATIONS.items():
        rows = read_csv(NOAA / "upstream" / (station + ".csv.gz"))
        assert [int(r["DATE"]) for r in rows] == list(range(1, 13))
        assert {r["STATION"] for r in rows} == {station}
        keys = [k for k in MEASURES if k in rows[0]]
        values = [[calendar.month_name[int(r["DATE"])], *(r[k].strip() for k in keys)] for r in rows]
        title = f"{name} — {station} — NOAA monthly climate normals, 1991–2020"
        write_table(NOAA / "originals" / (slug + ".md"), title, ["Month", *(MEASURES[k] for k in keys)], values)

    animals = read_csv(PALMER / "upstream/penguins_raw.csv.gz")
    fields = list(animals[0])
    grouped = defaultdict(list)
    for bird in animals:
        grouped[bird["studyName"], bird["Species"].split()[0]].append([bird[k] for k in fields])
    for (study, species), rows in grouped.items():
        path = PALMER / "originals" / f"{study.lower()}-{species.lower()}.md"
        write_table(path, f"Palmer penguin field measurements — {species} — {study}", fields, rows)


if __name__ == "__main__":
    project()
