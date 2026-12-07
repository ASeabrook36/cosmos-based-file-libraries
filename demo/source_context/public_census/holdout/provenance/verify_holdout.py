"""Rebuild a fresh Census question set from original worksheet XML and independent publisher CSVs."""

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[2] / "libraries/census"
sys.path.insert(0, str(HERE.parents[1]))
from verify_cohort import Native, csv_measure, row, sign  # noqa: E402


def stable(x):
    return (json.dumps(x, indent=2, ensure_ascii=False) + "\n").encode()


def checked_value(book, geo, metric, y):
    last = 5 if "CHG" in book.sheet_name else 4
    candidates = []
    for col in "BCDEFGHIJKLMNOPQRSTUVW":
        addr = col + str(book.names[geo])
        if addr not in book.cells:
            continue
        heads = book.labels(addr, last)
        labels = [" ".join(book.cells[h].split()) for h in heads]
        rank = any("National Ranking" in v for v in labels)
        m = metric.removeprefix("rank_")
        if rank != metric.startswith("rank_"):
            continue
        if m == "base":
            matches = bool("Estimates Base" in labels[-1] and "Change" not in " ".join(labels))
        elif m.startswith("jul"):
            matches = labels[-1] == m[3:] and any("Population Estimate" in x for x in labels[:-1])
        else:
            start = f"July 1, {y - 1}" if m.startswith("annual") else "April 1, 2020"
            matches = labels[-1] == ("Percent" if m.endswith("pct") else "Number") and any(
                x.startswith("Change, " + start + " to ") for x in labels
            )
        if matches:
            candidates.append((addr, heads))
    assert len(candidates) == 1, (geo, metric, candidates)
    return candidates[0]


def components(y, kind, geo, metric, books, datasets):
    f = f"census{y % 100:02}-{kind}.xlsx"
    book = books[f]
    addr, heads = checked_value(book, geo, metric, y)
    name = geo + " Region" if geo in {"Midwest", "Northeast", "South", "West"} else geo
    own = next(v for v in datasets[y] if v["NAME"] == name)
    raw = book.cells[addr]
    measure = metric.removeprefix("rank_")
    val, inputs = csv_measure(own, measure)
    if raw == "(X)":
        assert metric.startswith("rank_") and geo == "United States" and "Not applicable" in book.cells["A65"]
        val = None
    elif metric.startswith("rank_"):
        peers = [
            r for r in datasets[y] if r["SUMLEV"] == own["SUMLEV"] and (r["SUMLEV"] != "040" or r["STATE"] != "72")
        ]
        assert len(peers) == (4 if own["SUMLEV"] == "020" else 51)
        val = Decimal(1 + sum(csv_measure(p, measure)[0] > val for p in peers))
        assert val == Decimal(raw)
    elif raw == "-":
        assert metric.endswith("pct") and abs(val) < Decimal("0.05")
        assert "rounds to zero" in book.cells["A64"]
    elif metric.endswith("pct"):
        assert abs(val - Decimal(raw)) < Decimal("0.0000001")
    else:
        assert val == Decimal(raw)
    name = f + ".md"
    addrs = ["A2", "A" + str(row(addr)), *heads, addr] + (["A65"] if val is None else ["A64"] if raw == "-" else [])
    proof = {
        "year": y,
        "kind": kind,
        "geography": geo,
        "metric": metric,
        "source": f,
        "sheet": book.sheet_name,
        "address": addr,
        "raw": raw,
        "headers": {h: book.cells[h] for h in heads},
        "inputs": inputs,
        "csvName": own["NAME"],
        "csvSUMLEV": own["SUMLEV"],
        "computed": str(val) if val is not None else None,
    }
    return val, proof, (name, addrs)


def build():
    base = STUDY
    prior = json.loads((base / "provenance/independent-gold-check.json").read_bytes())
    csvs = {
        y: list(
            csv.DictReader(
                (base / "validation" / f"NST-EST{y}-ALLDATA.csv").read_text(encoding="utf-8-sig").splitlines()
            )
        )
        for y in (2024, 2025)
    }
    for y in csvs:
        assert sign(base / "validation" / f"NST-EST{y}-ALLDATA.csv") == prior["ALLDATA"][str(y)]["sha256"]
    books = {
        f: Native(base / "originals" / f) for f, h in prior["nativeSHA256"].items() if sign(base / "originals" / f) == h
    }
    assert len(books) == 4
    oldq = " ".join(r["question"] for r in json.loads((base / "evaluation/questions.json").read_bytes()))
    states = {r["NAME"] for r in csvs[2025] if r["SUMLEV"] == "040" and r["STATE"] != "72"}
    excluded = {s for s in states if re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", oldq)}
    pool = states - excluded

    def selected(slot, eligible):
        return min(
            eligible, key=lambda g: hashlib.sha256(f"census-source-holdout-20261203|{slot}|{g}".encode()).digest()
        )

    def pick(slot, eligible=None):
        name = selected(slot, pool if eligible is None else pool & set(eligible))
        pool.remove(name)
        return name

    def calc(y, s, m):
        own = next(r for r in csvs[y] if r["NAME"] == s)
        v = csv_measure(own, m.removeprefix("rank_"))[0]
        if m.startswith("rank_"):
            return 1 + sum(
                csv_measure(r, m.removeprefix("rank_"))[0] > v
                for r in csvs[y]
                if r["SUMLEV"] == "040" and r["STATE"] != "72"
            )
        return v

    rank_year = 2024
    for rank_year in range(2024, 2019, -1):
        elig = [
            s for s in pool if calc(2024, s, "rank_jul" + str(rank_year)) != calc(2025, s, "rank_jul" + str(rank_year))
        ]
        if elig:
            break
    else:
        rank_year = 2024
        elig = list(pool)
    s5 = pick("CH05", elig)
    s1 = pick("CH01", [s for s in pool if calc(2025, s, "rank_annual_pct") != calc(2025, s, "rank_cumulative_pct")])
    s2 = pick("CH02", [s for s in pool if calc(2024, s, "jul2022") != calc(2025, s, "jul2022")])
    s3 = pick("CH03")
    s4 = pick("CH04", [s for s in pool if calc(2024, s, "rank_annual_n") != calc(2024, s, "rank_cumulative_n")])
    region = selected("CH06", [r["NAME"].removesuffix(" Region") for r in csvs[2025] if r["SUMLEV"] == "020"])
    s7 = pick("CH07", [s for s in pool if calc(2025, s, "rank_base") != calc(2025, s, "rank_jul2025")])
    s8 = pick(
        "CH08", [s for s in pool if round(calc(2024, s, "annual_pct"), 1) != round(calc(2025, s, "annual_pct"), 1)]
    )
    s9 = pick("CH09")
    s11 = pick("CH11")
    division = selected("CH12", [r["NAME"] for r in csvs[2024] if r["SUMLEV"] == "030"])
    fields = (
        (
            "CH01",
            "ambiguous_period",
            (
                f"My Vintage 2025 CHG note says “{s1}, national rank by percent change through July "
                "1, 2025” but omits the start date. Which rank goes with a July 2024 start, and "
                "which with the April 2020 base?"
            ),
            [(2025, "chg", s1, "rank_annual_pct"), (2025, "chg", s1, "rank_cumulative_pct")],
        ),
        (
            "CH02",
            "historical_revision",
            (
                f"For {s2}, what July 1, 2022 estimate appears in each POP workbook, and what signed "
                "revision in people does Vintage 2025 minus Vintage 2024 imply?"
            ),
            [(2024, "pop", s2, "jul2022"), (2025, "pop", s2, "jul2022")],
        ),
        (
            "CH03",
            "count_vs_rank",
            (
                f"In the Vintage 2025 CHG sheet for {s3}, take the full interval from the April 2020 "
                "base through July 2025. What was the numeric change in residents, and what "
                "national rank did that numeric change receive?"
            ),
            [(2025, "chg", s3, "cumulative_n"), (2025, "chg", s3, "rank_cumulative_n")],
        ),
        (
            "CH04",
            "annual_vs_cumulative",
            (
                f"Using the 2024 CHG workbook for {s4}, give the national rank by numeric population "
                "change for July 2023–July 2024, then for April 2020–July 2024."
            ),
            [(2024, "chg", s4, "rank_annual_n"), (2024, "chg", s4, "rank_cumulative_n")],
        ),
        (
            "CH05",
            "rank_revision",
            (
                f"I have two population-ranking sheets covering July 1, {rank_year}. For {s5}, what "
                "national population rank is printed for that date in Vintage 2024 CHG and in "
                "Vintage 2025 CHG?"
            ),
            [(2024, "chg", s5, "rank_jul" + str(rank_year)), (2025, "chg", s5, "rank_jul" + str(rank_year))],
        ),
        (
            "CH06",
            "regional_peer_group",
            (
                f"For the {region} region, what July 1, 2025 population estimate and what rank among "
                "regions does the Vintage 2025 CHG table show?"
            ),
            [(2025, "chg", region, "jul2025"), (2025, "chg", region, "rank_jul2025")],
        ),
        (
            "CH07",
            "base_vs_estimate_rank",
            (
                f"What population rank does the 2025 CHG sheet give {s7} at the April 2020 estimates "
                "base and at July 1, 2025? Give the two ranks in that order."
            ),
            [(2025, "chg", s7, "rank_base"), (2025, "chg", s7, "rank_jul2025")],
        ),
        (
            "CH08",
            "successive_annual_windows",
            (
                f"What annual percentage change does the Vintage 2024 CHG workbook print for {s8} "
                "for July 2023–July 2024, and what annual percentage change does Vintage 2025 CHG "
                "show for July 2024–July 2025? Round each to one decimal place."
            ),
            [(2024, "chg", s8, "annual_pct"), (2025, "chg", s8, "annual_pct")],
        ),
        (
            "CH09",
            "routine",
            f"What July 1, 2021 resident population does the Vintage 2024 POP workbook give for {s9}?",
            [(2024, "pop", s9, "jul2021")],
        ),
        (
            "CH10",
            "national_rank_scope",
            (
                "For the United States total in Vintage 2024 CHG, what was the numeric change from "
                "the April 2020 base to July 2024? Is a national rank for that change printed as a "
                "number, and what does its cell marker mean?"
            ),
            [(2024, "chg", "United States", "cumulative_n"), (2024, "chg", "United States", "rank_cumulative_n")],
        ),
        (
            "CH11",
            "absent_components",
            (
                "Using these four POP and CHG workbooks, can I recover the births count and deaths "
                f"count separately for {s11} from July 2024 to July 2025? What do their "
                "population-change columns measure?"
            ),
            [],
        ),
        (
            "CH12",
            "absent_division",
            (
                "Do either edition’s state POP or CHG workbooks publish a July 1, 2024 population "
                f"row for the {division} Census Division as a single unit? If the division is "
                "missing, say so."
            ),
            [],
        ),
    )
    desc = {
        "cumulative_n": "numeric change from the April 2020 base to July of the vintage year",
        "annual_pct": "population change over the final July-to-July year, in percent",
        "rank_annual_n": "rank by numeric change during the last July-to-July year",
        "rank_cumulative_n": "rank by numeric change since the April 2020 base",
        "rank_annual_pct": "rank by percentage change during the last July-to-July year",
        "rank_cumulative_pct": "rank by percentage change since the April 2020 base",
        "rank_base": "population rank at the April 2020 estimates base",
    }
    gold = []
    questions = []
    checks = []
    sources = sorted(base.joinpath("corpus").glob("*.md"))

    def quotes(refs):
        result = {}
        for name, anchors in refs:
            lines = (base / "corpus" / name).read_text().splitlines()
            for addr in anchors:
                n = row(addr)
                line = lines[n - 1]
                anchor = re.search(rf"(?:^| \| ){addr}(?::[A-Z]+\d+)?=", line)
                assert anchor
                value, _ = json.JSONDecoder().raw_decode(line[anchor.end() :])
                raw = books[name.removesuffix(".md")].cells[addr]
                if value != raw:
                    assert abs(Decimal(value) - Decimal(raw)) < Decimal("0.0000001")
                result[name, n] = {"file": name, "start": n, "end": n, "quote": line}
        return [result[k] for k in sorted(result)]

    for qid, cat, q, slots in fields:
        facts = []
        values = []
        pointers = []
        for spec in slots:
            y, k, g, m = spec
            v, e, where = components(*spec, books, csvs)
            values.append(v)
            pointers.append(where)
            label = desc.get(
                m,
                (
                    f"July 1, {m[-4:]} national population rank"
                    if m.startswith("rank_jul")
                    else f"July 1, {m[-4:]} resident population"
                ),
            )
            if v is None:
                fact = (
                    "The US numeric-change rank is marked (X), meaning not applicable; no numeric "
                    "national rank is reported for the total."
                )
            else:
                label_value = f"{v:+.1f}%" if m.endswith("pct") and not m.startswith("rank_") else f"{v:,.0f}"
                if e["raw"] == "-":
                    label_value = "0.0% at the requested precision"
                if e["csvSUMLEV"] == "020" and m.startswith("rank_"):
                    label = f"July 1, {m[-4:]} rank among the four regions"
                fact = f"Vintage {y} {k.upper()} reports {label_value} for {g} ({label})."
            facts.append({"fact": fact, "evidence": quotes([where])})
            checks.append({"id": qid, **e})
        if qid == "CH02":
            change = values[1] - values[0]
            facts.append(
                {
                    "fact": f"The Vintage 2025 minus Vintage 2024 revision is {change:+,.0f} residents.",
                    "evidence": quotes(pointers),
                }
            )
            checks.append(
                {"id": qid, "derived": "2025 minus 2024", "inputs": [str(x) for x in values], "computed": str(change)}
            )
        if qid == "CH11":
            for b in books.values():
                assert s11 in b.names
                top = " ".join(v for a, v in b.cells.items() if row(a) <= 5).lower()
                assert "birth" not in top and "death" not in top
            own = next(r for r in csvs[2025] if r["NAME"] == s11)
            assert own["BIRTHS2025"] and own["DEATHS2025"]
            facts.append(
                {
                    "fact": (
                        "The sheets report total resident population or its net change; they do not break "
                        "the change into separately recoverable birth and death counts."
                    ),
                    "abstention": True,
                    "evidence": [],
                }
            )
            checks.append(
                {
                    "id": qid,
                    "scope": (
                        "No births or deaths measure in any workbook header. Independent ALLDATA has both "
                        "fields and is withheld from readers."
                    ),
                }
            )
        if qid == "CH12":
            assert all(division not in b.names and "Division" not in b.cells["A2"] for b in books.values())
            assert any(r["NAME"] == division and r["SUMLEV"] == "030" for r in csvs[2024])
            facts.append(
                {
                    "fact": f"The four state workbooks have no published row for {division} as a Census division.",
                    "abstention": True,
                    "evidence": [],
                }
            )
            checks.append(
                {
                    "id": qid,
                    "scope": (
                        f"{division} exists as a SUMLEV 030 row in ALLDATA and is absent from all four "
                        "complete workbook geography lists."
                    ),
                }
            )
        for i, c in enumerate(facts, 1):
            c["id"] = f"{qid}C{i}"
        questions.append({"id": qid, "question": q})
        gold.append({"id": qid, "category": cat, "question": q, "unanswerable": not slots, "claims": facts})
    source_proof = {
        "nativeSHA256": prior["nativeSHA256"],
        "csvSHA256": {k: v["sha256"] for k, v in prior["ALLDATA"].items()},
        "excludedPreviousStateNames": sorted(excluded),
        "dataChecks": checks,
    }
    data = {
        "evaluation/questions.json": stable(questions),
        "evaluation/gold.json": stable(gold),
        "provenance/agency-checks.json": stable(source_proof),
    }
    manifest = {
        "study": "Fresh Census same-workbook question transfer",
        "version": "1",
        "frozen": "2026-12-03",
        "documents": {f.name: sign(f) for f in sources},
        "questionsSHA256": hashlib.sha256(data["evaluation/questions.json"]).hexdigest(),
        "goldSHA256": hashlib.sha256(data["evaluation/gold.json"]).hexdigest(),
        "requiredFacts": sum(len(g["claims"]) for g in gold),
        "categoryCounts": dict(Counter(g["category"] for g in gold)),
        "samplingSHA256": sign(HERE / "sampling.md"),
        "nativeValidationSHA256": hashlib.sha256(data["provenance/agency-checks.json"]).hexdigest(),
        "verifierSHA256": sign(Path(__file__)),
        "sourceLibrary": "demo/source_context/libraries/census",
        "positiveQuestions": 10,
        "absenceQuestions": 2,
    }
    data["evaluation/manifest.json"] = stable(manifest)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write-new", action="store_true")
    a = p.parse_args()
    expected = build()
    for rel, raw in expected.items():
        f = HERE.parent / rel
        if a.write_new:
            if f.exists() and f.read_bytes() != raw:
                p.error("Refusing to replace an existing seal: " + str(f))
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(raw)
        assert f.read_bytes() == raw, (f, "frozen data differ")
    print(
        "Independently verified four XLSX files, two CSVs and",
        len(json.loads(expected["evaluation/questions.json"])),
        "questions.",
    )
