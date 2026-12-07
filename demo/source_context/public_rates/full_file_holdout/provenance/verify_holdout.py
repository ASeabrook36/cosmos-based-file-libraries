"""Select and independently check the national GSA holdout directly against every original spreadsheet row."""

import argparse
import datetime as dt
import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from lxml import etree
from openpyxl.utils.cell import column_index_from_string as col_num
from openpyxl.utils.cell import get_column_letter as col_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
LIB = ROOT / "demo/source_context/libraries"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SOURCES = ("zip26.xlsx", "zip27.xlsx", "rates26.xlsx", "rates27.xlsx", "breakdown.docx")


def read(p):
    return json.loads(p.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stable(x):
    return (json.dumps(x, indent=2, ensure_ascii=False) + "\n").encode()


def norm(x):
    return " ".join(x.split()).casefold()


def mdrow(line):
    return line.strip().removeprefix("| ").removesuffix(" |").split(" | ")


def rows(path):
    with ZipFile(path) as z:
        shared = etree.fromstring(z.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in i.iter(NS + "t")) for i in shared.iter(NS + "si")]
        with z.open("xl/worksheets/sheet1.xml") as stream:
            for _, r in etree.iterparse(stream, events=("end",), tag=NS + "row"):
                idx = int(r.get("r"))
                values = {}
                for c in r.iterchildren(NS + "c"):
                    col = re.match(r"[A-Z]+", c.get("r")).group()
                    v = c.findtext(NS + "v")
                    if c.get("t") == "s":
                        v = strings[int(v)] if v is not None else ""
                    if c.get("t") == "inlineStr":
                        v = "".join(t.text or "" for t in c.iter(NS + "t"))
                    if v is not None:
                        values[col_num(col)] = v
                if values:
                    yield idx, values
                r.clear()
                while r.getprevious() is not None:
                    del r.getparent()[0]


def shaped(path):
    header_row = 1 if path.name.startswith("zip") else 2
    headers = {}
    result = []
    for n, raw in rows(path):
        if n < header_row:
            continue
        if n == header_row:
            headers = {i: k.strip() for i, k in raw.items() if k.strip()}
            continue
        r = {h: raw.get(i, "") for i, h in headers.items()}
        r["_n"] = n
        r["_file"] = path.name
        if path.name.startswith("zip"):
            if "Zip" in r:
                r["ZIP"] = r["Zip"]
            assert re.fullmatch(r"\d{5}", r["ZIP"]) and r["FiscalYear"] == "20" + path.name[3:5]
        result.append(r)
    return headers, result


def prior_usage():
    zip_ids = set()
    names = set()
    qtexts = []
    for study in ("native-travel", "zip-collisions"):
        for path in (LIB / study / "corpus").glob("zip*.xlsx.md"):
            for line in path.read_text().splitlines()[2:]:
                r = mdrow(line)
                zip_ids.add(r[5])
                names.add(norm(r[1]))
        qtexts += [q["question"] for q in read(LIB / study / "evaluation/questions.json")]
    qtexts += [q["question"] for q in read(ROOT / "demo/source_context/public_rates/evaluation/questions.json")]
    assert len(zip_ids) == 159
    return zip_ids, names, norm(" ".join(qtexts))


def select_key(slot, items, key):
    return min(
        items, key=lambda r: hashlib.sha256(("gsa-national-fresh-20261203|" + slot + "|" + key(r)).encode()).digest()
    )


def contains_date(r, day):
    begin, end = r["SEASON BEGIN"].strip(), r["SEASON END"].strip()
    if not begin or not end:
        return False
    if "," in begin:
        return dt.datetime.strptime(begin, "%B %d, %Y").date() <= day <= dt.datetime.strptime(end, "%B %d, %Y").date()
    a = dt.datetime.strptime(begin, "%B %d")
    b = dt.datetime.strptime(end, "%B %d")
    start = (a.month, a.day)
    stop = (b.month, b.day)
    test = (day.month, day.day)
    return start <= test <= stop if start <= stop else test >= start or test <= stop


def build(originals, library):
    pinned = read(LIB / "native-travel/provenance/sources.json")["files"]
    assert all(sha((originals / f).read_bytes()) == pinned[f]["sha256"] for f in SOURCES)
    headers = {}
    zs = {}
    masters = {}
    for short in (26, 27):
        for kind in ("zip", "rates"):
            f = f"{kind}{short}.xlsx"
            headers[f], table = shaped(originals / f)
            if kind == "zip":
                assert len(table) == 42358
                groups = defaultdict(list)
                for r in table:
                    groups[r["ZIP"]].append(r)
                assert len(groups) == 40426
                zs[short] = groups
            else:
                masters[short] = [r for r in table if r.get("STATE") and r.get("DESTINATION")]
    used, oldnames, qtexts = prior_usage()
    used_names = set(oldnames)

    def new(name):
        n = norm(name)
        return (
            n
            and n != "standard rate"
            and n not in used_names
            and all(norm(part) not in qtexts for part in re.split(r"\s*/\s*", name) if len(part.strip()) >= 4)
        )

    def ok(rows):
        return any(new(r["Name"]) for r in rows) and all(
            new(r["Name"]) or norm(r["Name"]) == "standard rate" for r in rows
        )

    def take(rows):
        used.update(r["ZIP"] for r in rows)
        used_names.update(norm(r["Name"]) for r in rows)

    def eligible(y, duplicates=False):
        return ((k, rs) for k, rs in zs[y].items() if k not in used and (len(rs) > 1) == duplicates and ok(rs))

    groups = defaultdict(list)
    for r in masters[26]:
        groups[r["ID"], r["STATE"], norm(r["DESTINATION"])].append(r)
    day = dt.date(2026, 6, 15)
    candidates = []
    for _, rs in eligible(26):
        r = rs[0]
        ms = groups.get((r["DestinationID"], r["State"], norm(r["Name"])), [])
        if len(ms) < 2:
            continue
        covering = [m for m in ms if contains_date(m, day)]
        if len(covering) == 1 and covering[0]["FY26 Lodging Rate"] == r["Jun"]:
            candidates.append((r, covering[0]))
    z5, m5 = select_key("F05", candidates, lambda x: x[0]["ZIP"])
    take([z5])
    z3, g3 = select_key(
        "F03", ((z, rs) for z, rs in eligible(27, True) if len({r["Jul"] for r in rs}) > 1), lambda x: x[0]
    )
    take(g3)
    cand = []
    for z, rs in eligible(26, True):
        if len({r["Meals"] for r in rs}) < 2:
            continue
        for r in rs:
            if new(r["Name"]) and r["County"] and sum(t["County"] == r["County"] for t in rs) == 1:
                cand.append((z, rs, r))
    z4, g4, r4 = select_key("F04", cand, lambda x: x[0] + "|" + x[2]["County"])
    take(g4)
    z1, g1 = select_key("F01", ((z, g) for z, g in eligible(26) if z.startswith("0")), lambda x: x[0])
    take(g1)
    by_area = defaultdict(list)
    for r in masters[27]:
        by_area[r["STATE"], r["DESTINATION"]].append(r)
    dated = []
    for k, ms in by_area.items():
        if not new(k[1]):
            continue
        valid = [r for r in ms if contains_date(r, dt.date(2027, 2, 15))]
        if len(valid) == 1:
            dated.append(valid[0])
    m2 = select_key("F02", dated, lambda r: r["STATE"] + "|" + r["DESTINATION"])
    used_names.add(norm(m2["DESTINATION"]))
    cand = []
    for z, rs in eligible(26):
        other = zs[27].get(z, ())
        if len(other) == 1 and rs[0]["Name"] == other[0]["Name"] and rs[0]["Jun"] != other[0]["Jun"]:
            cand.append((rs[0], other[0]))
    z6a, z6b = select_key("F06", cand, lambda x: x[0]["ZIP"])
    take([z6a, z6b])
    z7, g7 = select_key("F07", eligible(27), lambda x: x[0])
    take(g7)
    a8 = select_key("F08", (k for k in by_area if new(k[1])), lambda k: "|".join(k))
    m8 = by_area[a8][0]
    assert not any("tax" in h.lower() for h in headers["rates27.xlsx"].values())
    assert len({r["Nov"] for rs in zs[27].values() for r in rs}) > 1
    coords = {}
    lines = {}
    corpus = library / "corpus"
    for f in headers:
        m = json.loads(gzip.decompress((library / "provenance" / (f + ".md.json.gz")).read_bytes()))
        assert m["sourceSHA256"] == pinned[f]["sha256"] and m["snapshotSHA256"] == sha(
            (corpus / (f + ".md")).read_bytes()
        )
        coords[f] = {
            native + offset: start + offset
            for start, end, native, _, _, role, _ in m["ranges"]
            if role in {"header", "data"}
            for offset in range(end - start + 1)
        }
        lines[f] = (corpus / (f + ".md")).read_text().splitlines()
    receipts = []

    def ev(records, cols):
        refs = {}
        for r in records:
            f = r["_file"]
            n = r["_n"]
            hdr = headers[f]
            name = f + ".md"
            header_native = 1 if f.startswith("zip") else 2
            hl = coords[f][header_native]
            ln = coords[f][n]
            arr = mdrow(lines[f][ln - 1])
            heads = mdrow(lines[f][hl - 1])
            addresses = {}
            for key in cols:
                idx = next(i for i, label in hdr.items() if key.casefold() == label.casefold())
                assert heads[idx - 1] == hdr[idx] and arr[idx - 1] == str(r[key]).strip(), (
                    f,
                    n,
                    key,
                    r[key],
                    arr[idx - 1],
                )
                addresses[col_name(idx) + str(n)] = {
                    "label": hdr[idx],
                    "raw": r[key],
                    "header": col_name(idx) + str(header_native),
                }
            for line in sorted({hl, ln, *([1] if f.startswith("rates") else [])}):
                refs[name, line] = {"file": name, "start": line, "end": line, "quote": lines[f][line - 1]}
            receipts.append(
                {
                    "source": f,
                    "sourceSHA256": pinned[f]["sha256"],
                    "worksheetRow": n,
                    "snapshotLine": ln,
                    "cells": addresses,
                }
            )
        return [refs[k] for k in sorted(refs)]

    zcommon = ["FiscalYear", "ZIP", "Name"]

    def zproof(rs, fields):
        return ev(rs, [*zcommon, *fields])

    def mproof(rs, extra):
        return ev(rs, ["STATE", "DESTINATION", *extra])

    qa = []

    def add(qid, cat, question, claims, absent=False):
        cs = [
            {"id": qid + "C" + str(i), "fact": fact, "evidence": e, **({"abstention": True} if absent else {})}
            for i, (fact, e) in enumerate(claims, 1)
        ]
        qa.append({"id": qid, "category": cat, "question": question, "unanswerable": absent, "claims": cs})

    add(
        "F01",
        "unique_zip",
        f"What September lodging amount does the FY2026 ZIP workbook print for ZIP {z1}?",
        [(f"The September lodging rate is ${g1[0]['Sep']}.", zproof(g1, ["Sep"]))],
    )
    add(
        "F02",
        "dated_master",
        (
            f"For {m2['DESTINATION']}, {m2['STATE']}, what lodging rate does the FY2027 "
            "master schedule list for February 15, 2027?"
        ),
        [
            (
                f"The applicable printed lodging rate is ${m2['FY27 Lodging Rate']}.",
                mproof([m2], ["SEASON BEGIN", "SEASON END", "FY27 Lodging Rate"]),
            )
        ],
    )
    vals = sorted({int(r["Jul"]) for r in g3})
    add(
        "F03",
        "unqualified_multiple",
        (
            f"Our itinerary specifies only ZIP {z3}. What are the distinct July lodging "
            "amounts printed for that ZIP in FY2027, across all its locality rows?"
        ),
        [
            (
                "The distinct July lodging amounts are " + ", ".join(f"${v}" for v in vals) + ".",
                zproof(g3, ["County", "Jul"]),
            )
        ],
    )
    add(
        "F04",
        "qualified_multiple",
        (
            f"For FY2026 ZIP {z4}, the itinerary names the county exactly as "
            f"“{r4['County']}”. What Meals figure is printed for that county?"
        ),
        [(f"The matching county row lists Meals of ${r4['Meals']}.", zproof([r4], ["County", "Meals"]))],
    )
    add(
        "F05",
        "zip_to_master",
        (
            f"For ZIP {z5['ZIP']} in FY2026, what DestinationID does the ZIP file give, and "
            "what season-begin and season-end dates does the matching master row print for "
            "the season containing June 15?"
        ),
        [
            (f"The ZIP file's DestinationID is {z5['DestinationID']}.", zproof([z5], ["DestinationID"])),
            (
                f"The matched FY2026 master row gives {m5['SEASON BEGIN']} through {m5['SEASON END']}.",
                zproof([z5], ["DestinationID"]) + mproof([m5], ["ID", "SEASON BEGIN", "SEASON END"]),
            ),
        ],
    )
    add(
        "F06",
        "same_zip_two_editions",
        (
            f"What June lodging amount does each ZIP workbook list for {z6a['ZIP']}? Label "
            "the FY2026 and FY2027 figures separately."
        ),
        [
            (f"FY2026 June lodging is ${z6a['Jun']}.", zproof([z6a], ["Jun"])),
            (f"FY2027 June lodging is ${z6b['Jun']}.", zproof([z6b], ["Jun"])),
        ],
    )
    add(
        "F07",
        "identifier_is_voucher",
        (
            f"My form shows expense voucher number {z7}. The destination ZIP, county and "
            "locality fields are blank. Can the FY2027 rate files establish one November "
            "lodging rate for this voucher from that information?"
        ),
        [("No unique rate is established. A voucher number does not supply the missing destination.", [])],
        True,
    )
    add(
        "F08",
        "absent_measure",
        (
            "Does the FY2027 master schedule give a hotel occupancy tax percentage for "
            f"{a8[1]}, {a8[0]}? If it does, what percentage is printed?"
        ),
        [("The FY2027 master schedule has no hotel occupancy tax percentage for that destination.", [])],
        True,
    )
    negatives = [
        {
            "id": "F07",
            "actualCollidingZIP": z7,
            "exampleCoordinates": zproof(g7, ["Nov", "County"]),
            "scope": (
                "The question identifies this value as a voucher number, not a destination. Geographic rates vary."
            ),
        },
        {
            "id": "F08",
            "existingLocation": a8,
            "exampleCoordinates": mproof([m8], ["FY27 Lodging Rate", "FY27 M&IE"]),
            "sourceHeader": headers["rates27.xlsx"],
        },
    ]
    qs = [{k: c[k] for k in ("id", "question")} for c in qa]
    full = {f.name: sha(f.read_bytes()) for f in sorted(corpus.glob("*.md"))}
    assert len(full) == 54
    original_proof = {
        "sourceSHA256": {k: pinned[k]["sha256"] for k in SOURCES},
        "previousZIPsExcluded": 159,
        "previousNamedDestinationsInSamples": len(oldnames - {"standard rate"}),
        "sourceCoordinateChecks": receipts,
        "nationalZIPDataRows": {str(y): sum(len(rs) for rs in groups.values()) for y, groups in zs.items()},
        "selectedSourceFamilies": {
            "F03": [{"worksheetRow": r["_n"], "name": r["Name"], "county": r["County"], "July": r["Jul"]} for r in g3],
            "F04": [
                {"worksheetRow": r["_n"], "name": r["Name"], "county": r["County"], "Meals": r["Meals"]} for r in g4
            ],
        },
        "negativeChecks": negatives,
        "selectedZIPs": [z1, z3, z4, z5["ZIP"], z6a["ZIP"], z7],
        "targetLocations": [
            g1[0]["Name"],
            m2["DESTINATION"],
            *(r["Name"] for r in g3),
            r4["Name"],
            z5["Name"],
            z6a["Name"],
            g7[0]["Name"],
            a8[1],
        ],
    }
    outputs = {
        "evaluation/questions.json": stable(qs),
        "evaluation/gold.json": stable(qa),
        "provenance/native-checks.json": stable(original_proof),
    }
    manifest = {
        "study": "New GSA questions on the complete native files in the mixed library",
        "version": "1",
        "frozen": "2026-12-03",
        "documents": full,
        "questionsSHA256": sha(outputs["evaluation/questions.json"]),
        "goldSHA256": sha(outputs["evaluation/gold.json"]),
        "requiredFacts": sum(len(q["claims"]) for q in qa),
        "positiveQuestions": 6,
        "abstentions": 2,
        "nativeValidationSHA256": sha(outputs["provenance/native-checks.json"]),
        "samplingSHA256": sha((HERE / "sampling.md").read_bytes()),
        "verifierSHA256": sha(Path(__file__).read_bytes()),
    }
    outputs["evaluation/manifest.json"] = stable(manifest)
    return outputs


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--originals", type=Path, required=True)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--write-new", action="store_true")
    a = p.parse_args()
    outputs = build(a.originals, a.library)
    for n, raw in outputs.items():
        dest = HERE.parent / n
        if a.write_new:
            if dest.exists() and dest.read_bytes() != raw:
                p.error("Refusing to replace a prior freeze: " + str(dest))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        assert dest.read_bytes() == raw
    print("Verified all eight questions against full original workbooks and the 54-file source library.")
