"""Recheck the held-out questions with an independent native openpyxl reader, including every matching ZIP row."""

import argparse
import datetime as dt
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string

HERE = Path(__file__).resolve().parent


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def audit(originals, corpus):
    material = read(HERE / "native-checks.json")
    manifest = read(HERE.parent / "evaluation/manifest.json")
    assert sha(HERE / "native-checks.json") == manifest["nativeValidationSHA256"]
    assert sha(HERE.parent / "evaluation/gold.json") == manifest["goldSHA256"]
    gold = {g["id"]: g for g in read(HERE.parent / "evaluation/gold.json")}
    snapshot = {f.name: f for f in corpus.glob("*.md")}
    assert {n: sha(p) for n, p in snapshot.items()} == manifest["documents"]
    selected = set(material["selectedZIPs"])
    wanted = defaultdict(lambda: defaultdict(list))
    for c in material["sourceCoordinateChecks"]:
        wanted[c["source"]][c["worksheetRow"]].append(c)
    families = defaultdict(lambda: defaultdict(list))
    masters = defaultdict(list)
    count = 0
    checked_cells = 0
    for name, digest in material["sourceSHA256"].items():
        assert sha(originals / name) == digest
        if not name.endswith(".xlsx"):
            continue
        wb = load_workbook(originals / name, read_only=True, data_only=True)
        s = wb.active
        s.reset_dimensions()
        hr = 1 if name.startswith("zip") else 2
        label_row = None
        for n, raw in enumerate(s.iter_rows(values_only=True), 1):
            if n == hr:
                label_row = [str(c).strip() if c is not None else "" for c in raw]
                continue
            if n < hr or not any(v not in (None, "") for v in raw):
                continue
            row = {h: v for h, v in zip(label_row, raw, strict=False) if h}
            if name.startswith("zip"):
                key = row.get("ZIP", row.get("Zip"))
                assert isinstance(key, str) and len(key) == 5
                if key in selected:
                    families[name][key].append(row)
                count += 1
            elif row.get("STATE") and row.get("DESTINATION"):
                masters[name].append(row)
            for c in wanted[name].get(n, []):
                assert c["snapshotLine"] == n + (1 if name.startswith("zip") else 2)
                for a, desc in c["cells"].items():
                    column = column_index_from_string(re.match(r"[A-Z]+", a)[0]) - 1
                    assert desc["header"] == re.match(r"[A-Z]+", a)[0] + str(hr)
                    display = "" if raw[column] is None else str(raw[column])
                    assert label_row[column] == desc["label"] and display == desc["raw"], (
                        name,
                        a,
                        label_row[column],
                        desc["label"],
                        raw[column],
                        desc["raw"],
                    )
                    checked_cells += 1
        wb.close()
    assert count == 84716

    def facts(q):
        return " ".join(c["fact"] for c in gold[q]["claims"])

    def money(q):
        return [int(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", facts(q))]

    z1, z3, z4, z5, z6, z7 = material["selectedZIPs"]
    a = families["zip26.xlsx"]
    b = families["zip27.xlsx"]
    assert len(a[z1]) == 1 and money("F01") == [a[z1][0]["Sep"]]
    mname = next(
        r["DESTINATION"]
        for r in masters["rates27.xlsx"]
        if f"{r['DESTINATION']}, {r['STATE']}" in gold["F02"]["question"]
    )
    day = dt.date(2027, 2, 15)
    rates = [
        r["FY27 Lodging Rate"]
        for r in masters["rates27.xlsx"]
        if r["DESTINATION"] == mname
        and dt.datetime.strptime(r["SEASON BEGIN"], "%B %d, %Y").date()
        <= day
        <= dt.datetime.strptime(r["SEASON END"], "%B %d, %Y").date()
    ]
    assert rates == money("F02")
    assert len(b[z3]) > 1 and sorted({r["Jul"] for r in b[z3]}) == money("F03")
    county = re.search("“([^”]+)”", gold["F04"]["question"])[1]
    assert len(a[z4]) > 1 and [r["Meals"] for r in a[z4] if r["County"] == county] == money("F04")
    assert len(a[z5]) == 1
    sid = a[z5][0]["DestinationID"]
    assert str(sid) in facts("F05")
    same = [r for r in masters["rates26.xlsx"] if r["ID"] == sid and r["STATE"] == a[z5][0]["State"]]
    assert len(same) > 1

    def may_to_june(r):
        anchor = dt.date(2026, 6, 15)
        first = dt.datetime.strptime(r["SEASON BEGIN"] + " 2026", "%B %d %Y").date()
        last = dt.datetime.strptime(r["SEASON END"] + " 2026", "%B %d %Y").date()
        return first <= anchor <= last if first <= last else anchor >= first or anchor <= last

    match = [r for r in same if may_to_june(r)]
    assert len(match) == 1
    assert match[0]["SEASON BEGIN"] + " through " + match[0]["SEASON END"] in facts("F05")
    assert len(a[z6]) == len(b[z6]) == 1 and [a[z6][0]["Jun"], b[z6][0]["Jun"]] == money("F06")
    assert gold["F07"]["unanswerable"] and b[z7] and "voucher number " + z7 in gold["F07"]["question"]
    assert gold["F08"]["unanswerable"] and any(
        r["DESTINATION"] + ", " + r["STATE"] in gold["F08"]["question"] for r in masters["rates27.xlsx"]
    )
    assert not any("tax" in key.lower() for key in masters["rates27.xlsx"][0])
    quotes = 0
    for g in gold.values():
        for f in g["claims"]:
            for ref in f["evidence"]:
                actual = snapshot[ref["file"]].read_text().splitlines()
                assert "\n".join(actual[ref["start"] - 1 : ref["end"]]) == ref["quote"]
                quotes += 1
    return {
        "questions": len(gold),
        "verifiedOriginalZIPRows": count,
        "verifiedNativeCellBindings": checked_cells,
        "verifiedQuotedRanges": quotes,
        "crossFileIDSeasonMatches": 1,
        "independentlyCheckedAbsences": 2,
        "goldSHA256": manifest["goldSHA256"],
        "method": "Separate openpyxl native scan, full ZIP-key grouping and temporal master joins.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--originals", type=Path, required=True)
    p.add_argument("--corpus", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(audit(a.originals, a.corpus), indent=2))
