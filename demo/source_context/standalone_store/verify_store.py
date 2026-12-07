"""Verify the portable Census worksheet database with the Python standard library alone."""

import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FORMAT = "fli.worksheet.evidence.v1"
ORIGINALS = {
    "NST-EST2022-POP.xlsx": "17c84129cf97ca024214a0b117809eff33e764114cc35feaeb7d6231f6a1c95c",
    "NST-EST2023-CHG.xlsx": "26bc2cb71b5c54f1eba51ee4286d5b05c444451823d2874ebe5322efe39424c2",
    "census24-chg.xlsx": "ee046efe75e618605340fd3600172c99dce90c492bea750cd9ae59114294334d",
    "census24-pop.xlsx": "4a98cd464d3f9e122e74b47b38f1584e78e9077f4b36be1cabf7a79ab5942852",
    "census25-chg.xlsx": "bbeaab5395322d753da35b907fb36d7fc6ecc42dbfa968fa72d23d16e7d46c07",
    "census25-pop.xlsx": "20a556d397a46b484dcc78785482a16d06dbf9159e67971fa69b1244b09c7559",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stamp(path):
    data = path.read_bytes()
    return {"sha256": sha(data), "bytes": len(data)}


def normalized(s):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s).casefold()))


def rc(address):
    match = re.fullmatch(r"([A-Z]+)([1-9]\d*)", address)
    require(match, "Invalid native coordinate " + address)
    # The six audited workbooks end at W or earlier.
    require(len(match[1]) == 1, "Unexpected column outside the six pinned sources")
    return int(match[2]), ord(match[1]) - 64


def native_original(path):
    """Read the actual worksheet XML, strings, merges and authored header declaration independently."""
    require(stamp(path)["sha256"] == ORIGINALS[path.name], "Changed original " + path.name)
    with ZipFile(path) as z:
        w = ET.fromstring(z.read("xl/workbook.xml")).find(NS + "sheets")
        require(w is not None and len(w) == 1, "Expected one native worksheet")
        sheet = w[0].get("name")
        st = ET.fromstring(z.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in s.iter(NS + "t")) for s in st]
        xml = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    cells = {}
    for cell in xml.iter(NS + "c"):
        v = cell.findtext(NS + "v")
        if v is None:
            continue
        kind = cell.get("t", "n")
        require(cell.find(NS + "f") is None and kind in ("s", "n"), "Unhandled native cell type")
        text = strings[int(v)] if kind == "s" else str(float(v)) if any(c in v for c in ".eE") else str(int(v))
        cells[cell.attrib["r"]] = text
    merges = {m.attrib["ref"].split(":")[0]: m.attrib["ref"] for m in xml.iter(NS + "mergeCell")}
    byrow = defaultdict(dict)
    for key, value in sorted(cells.items(), key=lambda kv: rc(kv[0])):
        byrow[rc(key)[0]][merges.get(key, key)] = value
    declaration = [
        m
        for text in cells.values()
        if (
            m := re.search(
                r"row headers? in column ([A-Z]+) and column headers? in rows? (\d+) (?:through|to) (\d+)", text, re.I
            )
        )
    ]
    require(len(declaration) == 1, "Missing native header declaration")
    key = declaration[0][1].upper()
    top, end = map(int, declaration[0].groups()[1:])
    headers = {k: v for n in range(top, end + 1) for k, v in byrow[n].items()}
    width = max(rc(k.split(":")[-1])[1] for k in headers)
    columns = {}
    for c in range(1, width + 1):
        col = chr(64 + c)
        trail = []
        for n in range(top, end + 1):
            covers = []
            for rng in headers:
                left, right = rng.split(":")[0], rng.split(":")[-1]
                r0, c0 = rc(left)
                r1, c1 = rc(right)
                if r0 <= n <= r1 and c0 <= c <= c1:
                    covers.append(rng)
            require(len(covers) == 1, f"Missing or ambiguous header at {col}{n}")
            if not trail or trail[-1] != covers[0]:
                trail.append(covers[0])
        columns[col] = trail
    contexts = []
    for n, coords in byrow.items():
        if len(coords) != 1:
            continue
        addr, text = next(iter(coords.items()))
        role = None
        if n < top and "row headers in column" not in text.lower() and rc(addr.split(":")[-1])[1] == width:
            role = "title"
        if text.lower().startswith("release date:"):
            role = "date"
        if role:
            contexts.append({"role": role, "row": n, "cells": coords})
    header = {"keyColumn": key, "context": contexts, "columns": columns, "labels": headers}
    projection = "".join(
        " | ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in byrow[n].items()) + "\n"
        for n in range(1, max(byrow) + 1)
    )
    source = {
        "workbook": path.name,
        "workbookSHA256": ORIGINALS[path.name],
        "worksheet": sheet,
        "snapshot": path.name + ".md",
        "sourceSHA256": sha(projection.encode()),
    }
    groups = defaultdict(list)
    for n, row in byrow.items():
        if n <= end or len(row) < 2 or f"{key}{n}" not in cells:
            continue
        label = normalized(cells[f"{key}{n}"])
        groups[label].append([n, [cells.get(f"{col}{n}") for col in columns]])
    return source, header, groups


def verify(db_path, sql_path, books=None):
    db_path, sql_path = db_path.resolve(), sql_path.resolve()
    stamp_db, stamp_sql = stamp(db_path), stamp(sql_path)
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity check failed")
        require(
            db.execute("SELECT id,layout,library,format FROM config").fetchall() == [(1, "shared", "census", FORMAT)],
            "Unexpected library layout",
        )
        partitions = defaultdict(dict)
        raw_bytes = 0
        counts = Counter()
        for pk, iden, digest, raw in db.execute("SELECT pk,id,digest,body FROM item ORDER BY pk,id"):
            raw_bytes += len(raw)
            require(sha(raw) == digest, "Item checksum changed: " + iden)
            b = json.loads(raw)
            require(
                b["pk"] == pk and b["id"] == iden and b["kind"] in ("active", "headers", "rows"), "Wrong item identity"
            )
            partitions[pk][iden] = b
            counts[b["kind"]] += 1
        require(len(partitions) == len(ORIGINALS) == counts["active"] == counts["headers"], "Wrong partition count")
        audited = {}
        for pk, items in partitions.items():
            head = items["active"]
            rev = head["revision"]
            src = head["source"]
            name = src["workbook"]
            require(name in ORIGINALS and src["workbookSHA256"] == ORIGINALS[name], "Wrong original checksum")
            require(
                head["kind"] == "active" and head["library"] == "census" and pk == sha(packed(["census", name])),
                "Active pointer belongs to a different workbook",
            )
            hid = "headers:" + rev
            h = items[hid]
            require(h["kind"] == "headers" and h["revision"] == rev, "Unlinked shared header")
            hdr = {k: h[k] for k in ("keyColumn", "context", "columns", "labels")}
            require(sha(packed([FORMAT, src, hdr])) == rev, "Mutable or mismatched worksheet generation")
            native_groups = None
            if books is not None:
                source, header, native_groups = native_original(books[name])
                require(source == src and header == hdr, "Native header, source or snapshot differs: " + name)
            seen = set()
            native_rows = set()
            slots = 0
            for iden, r in items.items():
                if iden in ("active", hid):
                    continue
                key = r["key"]
                require(
                    r["kind"] == "rows"
                    and r["revision"] == rev
                    and r["headerId"] == hid
                    and iden == "rows:" + rev + ":" + sha(packed(key)),
                    "Mismatched keyed row " + iden,
                )
                if native_groups is not None:
                    require(r["rows"] == native_groups.get(key), "Native row differs: " + name + " / " + key)
                seen.add(key)
                cols = list(hdr["columns"])
                for n, values in r["rows"]:
                    require(n not in native_rows and len(values) == len(cols), "Missing or duplicate physical row")
                    require(normalized(values[cols.index(hdr["keyColumn"])]) == key, "Incorrect row label")
                    native_rows.add(n)
                    slots += len(values)
            if native_groups is not None:
                require(seen == set(native_groups), "Missing original data row groups")
            audited[name] = {
                "partition": pk,
                "revision": rev,
                "headerId": hid,
                "workbookSHA256": src["workbookSHA256"],
                "snapshotSHA256": src["sourceSHA256"],
                "worksheet": src["worksheet"],
                "rowGroups": len(seen),
                "physicalRows": len(native_rows),
                "cellSlots": slots,
            }
        require(set(audited) == set(ORIGINALS), "Workbook identities differ")
        sql = sql_path.read_text()
        cursor = db.execute(sql)
        result = [dict(zip([i[0] for i in cursor.description], r, strict=True)) for r in cursor]
        expected = [
            ("P52", "7984", "Change, July 1, 2024 to July 1,2025 > Number"),
            ("R52", "48438", "Change, April 1, 2020 to July 1,2025 > Number"),
        ]
        require(
            [(r["cell"], r["value"], r["full_header_path"]) for r in result] == expected, "Unexpected cell examples"
        )
        require(
            all(
                r["leaf"] == "Number"
                and r["printed_row"] == ".South Dakota"
                and r["printed_release"] == "Release Date: January 2026"
                for r in result
            ),
            "Example scope changed",
        )
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql)]
        for alias in ("a", "r", "h"):
            require(
                any("SEARCH " + alias + " USING PRIMARY KEY (pk=? AND id=?)" in s for s in plan),
                "Missing keyed item read",
            )
        return {
            "database": stamp_db,
            "sql": stamp_sql,
            "storeItems": dict(counts),
            "serializedItemsBytes": raw_bytes,
            "workbooks": dict(sorted(audited.items())),
            "example": result,
            "keyedReads": ["active revision", "normalized row key in revision", "shared header in same revision"],
        }
    finally:
        db.close()


def find_books(folders):
    files = {}
    for directory in folders:
        for name in ORIGINALS:
            path = directory / name
            if path.is_file():
                require(name not in files, "Duplicate source " + name)
                files[name] = path
    require(set(files) == set(ORIGINALS), "Supply directories containing all six original XLSX files")
    return files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true", required=True)
    p.add_argument("--database", type=Path, default=HERE / "worksheet-cells.sqlite")
    p.add_argument("--sql", type=Path, default=HERE / "south-dakota.sql")
    p.add_argument("--receipt", type=Path, default=HERE / "receipt.json")
    p.add_argument(
        "--originals", nargs="+", type=Path, help="Optional directories for physical checks against all six XLSX files"
    )
    a = p.parse_args()
    try:
        receipt = json.loads(a.receipt.read_bytes())
        require(stamp(a.sql) == receipt["verifiedExport"]["sql"], "SQL checksum or size differs from the receipt")
        require(
            stamp(a.database) == receipt["verifiedExport"]["database"],
            "Database checksum or size differs from the receipt",
        )
        evidence = verify(a.database, a.sql, find_books(a.originals) if a.originals else None)
        require(evidence == receipt["verifiedExport"], "Export differs from the packaged verification receipt")
        count = sum(v["physicalRows"] for v in evidence["workbooks"].values())
        print(f"OK: {len(evidence['workbooks'])} workbooks, {count} physical rows.")
        print("Original XML cells checked." if a.originals else "Item hashes and generation references checked.")
        for r in evidence["example"]:
            print(r["cell"], r["value"], r["full_header_path"], sep=" | ")
    except (KeyError, OSError, ValueError, sqlite3.Error) as exc:
        p.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
