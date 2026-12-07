"""Independently find the historical transfer answers in complete native XLSX sheets and verify their citations."""

import argparse
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

ED = Path(__file__).resolve().parents[1] / "public_rates/edition_transfer/evaluation"
CITIES = {"round rock", "nantucket", "worcester", "rochester", "cody"}
ZIPS = {"07205", "68046", "25076", "98361", "52548"}


def sha(v):
    return hashlib.sha256(v).hexdigest()


def data(path):
    return json.loads(path.read_bytes())


def review(originals, library, evaluation):
    manifest = data(evaluation / "manifest.json")
    native = data(library / "provenance/manifest.json")
    gold = data(evaluation / "gold.json")
    assertions = [
        (
            r["id"],
            r["question"],
            r["unanswerable"],
            [(c["id"], c["fact"], c.get("abstention", False)) for c in r["claims"]],
        )
        for r in gold
    ]
    assertions_sha = sha(json.dumps(assertions, ensure_ascii=False, separators=(",", ":")).encode())
    assert assertions_sha == "338f99268f48a8101405cffae68ace374f5d9eea68fcef84bfaa9dae82457b8b", (
        "Review changed questions or expected facts afresh"
    )
    assert sha((evaluation / "gold.json").read_bytes()) == manifest["goldSHA256"]
    assert sha((evaluation / "questions.json").read_bytes()) == manifest["questionsSHA256"]
    assert [(r["id"], r["question"]) for r in gold] == [
        (r["id"], r["question"]) for r in data(evaluation / "questions.json")
    ]
    by = defaultdict(list)
    meta = {}
    lines = {}
    rows_seen = {}
    for name, source in manifest["originals"].items():
        file = originals / name
        snapshot = name + ".md"
        m = native["snapshots"][snapshot]
        raw = (library / "corpus" / snapshot).read_bytes()
        lm = (library / "provenance" / (snapshot + ".json.gz")).read_bytes()
        assert sha(file.read_bytes()) == source["sha256"] and sha(raw) == m["sha256"] == manifest["documents"][snapshot]
        assert sha(lm) == m["mapSHA256"]
        coords = json.loads(gzip.decompress(lm))
        assert coords["selection"] == "complete" and coords["selectedRows"] == coords["availableRows"]
        loc = {
            xl + n - lo: (n, role)
            for lo, hi, xl, _first, _last, role, _style in coords["ranges"]
            for n in range(lo, hi + 1)
        }
        lines[snapshot] = raw.decode().splitlines()
        wb = load_workbook(file, read_only=True, data_only=False)
        try:
            assert wb.sheetnames == [m["sheet"]]
            ws = wb.active
            hits = Counter()
            hdr = 2 if name.startswith("rates") else 1
            for n, row in enumerate(ws.rows, 1):
                vals = [c.value for c in row]
                if n == hdr:
                    headers = [str(v) for v in vals]
                if not any(v not in ("", None) for v in vals):
                    continue
                hits["populatedRows"] += 1
                for v in vals:
                    if isinstance(v, str):
                        for what, pat in (
                            ("voucherMentions", r"\bvoucher"),
                            ("occupancyTaxMentions", r"occupancy.{0,20}tax|tax.{0,20}occupancy"),
                        ):
                            if re.search(pat, v, re.I):
                                hits[what] += 1
                if n <= hdr:
                    if n == 1 and hdr == 2:
                        by[name, "title"].append((n, vals, loc[n][0]))
                    continue
                if hdr == 2:
                    key = str(vals[2]).strip().casefold()
                    if key not in CITIES:
                        continue
                else:
                    key = str(vals[5]).strip()
                    if key not in ZIPS:
                        continue
                    assert isinstance(vals[5], str) or (row[5].number_format == "00000" and not key.startswith("0"))
                by[name, key].append((n, vals, loc[n][0]))
            rows_seen[name] = hits["populatedRows"]
            meta[name] = {
                "sheet": ws.title,
                "headers": headers,
                "headerPhysicalRow": hdr,
                "headerSnapshotLine": loc[hdr][0],
                "originalSHA256": source["sha256"],
                "snapshotSHA256": m["sha256"],
                "populatedRows": hits["populatedRows"],
                "voucherMentions": hits["voucherMentions"],
                "occupancyTaxMentions": hits["occupancyTaxMentions"],
            }
        finally:
            wb.close()
    output = {}

    def fact(case, specs):
        result = []
        for f, key, cond, columns, expected in specs:
            good = [r for r in by[f, key] if cond is None or cond(r[1])]
            assert len(good) == 1, (f, key, len(good))
            n, vals, ln = good[0]
            vals = [vals[i - 1] for i in columns]
            assert vals == expected, (case, vals, expected)
            result.append(
                {
                    "workbook": f,
                    "sheet": meta[f]["sheet"],
                    "cells": dict(zip([get_column_letter(i) + str(n) for i in columns], vals, strict=True)),
                    "snapshot": f + ".md",
                    "rowCitation": f"{f}.md:L{ln}-L{ln}",
                }
            )
        output[case] = result

    fact("E01", [("rates21.xlsx", "round rock", None, [2, 5, 6, 7], ["TX", "", "", 102])])
    fact(
        "E02",
        [
            (
                "rates22.xlsx",
                "nantucket",
                lambda v: v[4] == "October 1",
                [3, 5, 6, 7],
                ["Nantucket", "October 1", "May 31", 163],
            )
        ],
    )
    assert [(r[1][4], r[1][5], r[1][6]) for r in by["rates22.xlsx", "nantucket"]] == [
        ("October 1", "May 31", 163),
        ("June 1", "September 30", 354),
    ]
    fact(
        "E03",
        [
            (f, "worcester", None, [2, 3, 8], ["MA", "Worcester", v])
            for f, v in (("rates21.xlsx", 61), ("rates22.xlsx", 69))
        ],
    )
    assert len(by["rates22.xlsx", "rochester"]) == 2
    fact(
        "E04",
        [
            ("rates22.xlsx", "rochester", lambda v, s=st: v[1] == s, [2, 3, 5, 6, 7], [st, "Rochester", "", "", v])
            for st, v in (("MN", 133), ("NY", 114))
        ],
    )
    fact("E05", [("zip22.xlsx", "07205", None, [6, 7, 20], ["07205", 2022, 69])])
    assert len(by["zip23.xlsx", "68046"]) == 2
    fact(
        "E06",
        [
            ("zip23.xlsx", "68046", lambda v, s=place: v[1] == s, [2, 6, 7, 16], [place, "68046", 2023, v])
            for place, v in (("Standard Rate", 98), ("Omaha", 110))
        ],
    )
    fact(
        "E07",
        [
            (f, "25076", None, [6, 7, 16], ["25076", y, v])
            for f, y, v in (("zip22.xlsx", 2022, 96), ("zip23.xlsx", 2023, 98))
        ],
    )
    fact("E08", [("zip23.xlsx", "98361", None, [6, 7, 8], ["98361", 2023, 98])])
    assert all(m["voucherMentions"] == m["occupancyTaxMentions"] == 0 for m in meta.values())
    voucher_decoy = [
        {"file": f, "physicalRow": r[0], "zipColumn": f"F{r[0]}", "nameAsZIP": r[1][1], "snapshotLine": r[2]}
        for f in ("zip22.xlsx", "zip23.xlsx")
        for r in by[f, "52548"]
    ]
    assert voucher_decoy and all("voucher" not in " ".join(m["headers"]).lower() for m in meta.values())
    output["E09"] = {
        "absence": "No voucher field or voucher-to-destination mapping in any of four sole worksheets.",
        "sameDigitsAsPrintedZIP": voucher_decoy,
    }
    output["E10"] = {
        "absence": "No occupancy-tax percentage field in FY2022 Master!A2:H2.",
        "availableColumns": meta["rates22.xlsx"]["headers"],
        "source": "rates22.xlsx.md:L3-L3",
    }
    fact("E11", [("rates22.xlsx", "title", None, [2], ["FY2022 Per Diem Rates - Effective October 1, 2021"])])
    assert len(by["rates21.xlsx", "cody"]) == 2
    fact(
        "E12",
        [
            ("rates21.xlsx", "cody", lambda v, s=start: v[4] == s, [3, 5, 6, 7], ["Cody", start, end, rate])
            for start, end, rate in (("October 1", "May 31", 131), ("June 1", "September 30", 210))
        ],
    )
    for r in gold:
        positions = output[r["id"]]
        for i, c in enumerate(r["claims"]):
            for e in c["evidence"]:
                assert e["start"] == e["end"]
                assert lines[e["file"]][e["start"] - 1] == e["quote"]
            if isinstance(positions, list):
                assert positions[i]["rowCitation"] in {f"{e['file']}:L{e['start']}-L{e['end']}" for e in c["evidence"]}
    return {
        "schema": "fli.four-workbook-independent-question-review.v1",
        "goldSHA256": manifest["goldSHA256"],
        "questionAndExpectedFactSHA256": assertions_sha,
        "questionsSHA256": manifest["questionsSHA256"],
        "reviewScriptSHA256": sha(Path(__file__).read_bytes()),
        "sources": meta,
        "questions": output,
        "verifiedPositiveClaims": sum(len(v) for v in output.values() if isinstance(v, list)),
        "verifiedTrueAbsences": 2,
        "totalPopulatedRowsScanned": sum(rows_seen.values()),
        "coverageSensitivity": {
            "titleOnlyE11": "B1 alone is sufficient. The originally proposed header-line requirement was extraneous.",
            "masterEdition": (
                "G2 and H2 already label the fiscal year for the amount. A title need not be cited "
                "again when header and row identify the requested rate."
            ),
            "blankSeasons": (
                "E01 and E04 supply one unqualified annual rate per named destination. The blank "
                "seasonal columns do not give literal January-specific dates."
            ),
            "negatives": (
                "E09 and E10 are abstention claims without annotated positive evidence. "
                "Completeness-of-positive-source metrics have no target for either."
            ),
        },
        "providerCalls": 0,
        "azureRequests": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("originals", "library", "output"):
        p.add_argument("--" + k, type=Path, required=True)
    p.add_argument("--evaluation", type=Path, default=ED)
    a = p.parse_args()
    d = review(a.originals, a.library, a.evaluation)
    a.output.write_text(json.dumps(d, indent=2) + "\n")
    print(d["verifiedPositiveClaims"], d["verifiedTrueAbsences"], d["totalPopulatedRowsScanned"])
