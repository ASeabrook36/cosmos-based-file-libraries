"""Count complete source witnesses at the coordinates explicitly cited in saved ordinary-line answers."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

from fli_demo.file_library_import import build as import_native
from fli_demo.source_context import table_cells
from fli_demo.table_line_open import TableLineOpener

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "demo/table_citation_lab"
OUT = ROOT / "records/table-citation-lab-20261206"
PRIOR = ROOT / "records/row-header-trial-20261206"
NATIVE = OUT / "native"
NUMBER = r"([1-9][0-9]{0,6})(?:\s*[-–—]\s*[Ll]?([1-9][0-9]{0,6}))?"
FOLLOW = re.compile(r"(?:\s*[,;]\s*(?:and\s+)?|\s+and\s+)[Ll](?:ines?\s+)?" + NUMBER + r"(?![\w–—-])")


# Bare numeric ranges inherit a preceding explicit "lines" label only inside the same citation.
BARE = re.compile(r"(?:\s*[,;]\s*(?:and\s+)?|\s+and\s+)([1-9][0-9]{0,6})\s*[-–—]\s*([1-9][0-9]{0,6})(?=\s*[,;\])])")


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def lines(folder):
    return {p.name: p.read_bytes().decode().splitlines() for p in folder.glob("*.md")}


def literal(answer, docs, visible):
    """A filename must be exact. A continuation inherits it only inside the same matched citation brackets."""
    names = "|".join(map(re.escape, sorted(docs, key=len, reverse=True)))
    fully = re.compile(
        r"(?<![\w./-])("
        + names
        + r")`?(?:\s*:\s*(?:[Ll](?:ines?\s+)?)?|[ ,]+[Ll](?:ines?\s+)?)"
        + NUMBER
        + r"(?![\w–—-])"
    )
    items = []
    ranges = set()
    for match in fully.finditer(answer):
        doc, first, last = match.groups()
        found = [(int(first), int(last or first), match[0], False)]
        # A continuation cannot cross another named document, ordinary prose, a sentence or enclosing bracket.
        start = match.start()
        prefix = re.search(r"[\[(][^\[\]()\n]*$", answer[:start])
        end = match.end()
        if prefix:
            closing = "]" if prefix[0][0] == "[" else ")"
            following = re.match(r"[^\[\]()\n]*" + re.escape(closing), answer[end:])
            if following:
                boundary = end + len(following[0])
                while tail := FOLLOW.match(answer, end, boundary) or (
                    re.search(r"\blines?\s+", match[0], re.IGNORECASE) and BARE.match(answer, end, boundary)
                ):
                    a, b = tail.groups()
                    found.append((int(a), int(b or a), tail[0], True))
                    end = tail.end()
        for lo, hi, form, abbrev in found:
            within = 1 <= lo <= hi <= len(docs[doc])
            coordinates = {(doc, n) for n in range(lo, hi + 1)} if within else set()
            valid = within and coordinates <= visible
            if valid:
                ranges.update(coordinates)
            items.append(
                dict(form=form, document=doc, first=lo, last=hi, completeRangeVisible=valid, abbreviated=abbrev)
            )
    return ranges, items


def detail(items, docs):
    return [{"coordinate": f"{d}:L{n}", "line": docs[d][n - 1]} for d, n in sorted(items)]


def fmt(coords):
    return [f"{d}:L{n}" for d, n in sorted(coords)]


def coord(ref):
    d, n = ref.rsplit(":L", 1)
    return d, int(n)


def gold_for(folder, source):
    result = {}
    for q in read(folder / "gold.json"):
        required = set()
        for fact in q["facts"]:
            for e in fact["evidence"]:
                doc = e["document"]
                hits = [n for n, line in enumerate(source[doc], 1) if line == e["quote"]]
                if len(hits) != 1:
                    raise ValueError(f"Gold line is missing or ambiguous in {q['id']}, {doc}")
                required.add((doc, hits[0]))
        result[q["id"]] = required
    return result


def verified_visible(packets, source):
    visible = set()
    delivered = []
    for packet in packets:
        for s in packet["sources"]:
            d, lo, hi = s["document"], s["start_line"], s["end_line"]
            original = source[d][lo - 1 : hi]
            assert len(original) == hi - lo + 1 and s["text"].splitlines() == original
            visible.update((d, n) for n in range(lo, hi + 1))
            delivered.append(s)
    return visible, delivered


def header_coords(series, reader, answer, delivered, visible, docs, published_openings):
    if series == "native":
        # The sealed native opener maps physical Office headers to canonical projection coordinates.
        joined = [(d["reference"], d["headers"]) for d in published_openings]
    else:
        originals = []
        for s in delivered:
            lo, hi = s["start_line"], s["end_line"]
            originals.append(reader.context.owners[s["document"], lo].evidence(lo, hi))
        joined = []
        for link in reader.bind(answer, originals)["links"]:
            opened = reader.open(link["target"])
            joined.append((link["reference"], [opened["header"]["citation"]]))
        if published_openings is not None:
            assert [(x[0], [x[1]]) for x in published_openings] == joined
    added = set()
    for raw, headers in joined:
        assert raw in answer
        for h in headers:
            coords, items = literal(h, docs, visible)
            assert len(coords) == len(items) == 1 and items[0]["completeRangeVisible"]
            added |= coords
    return added, joined


def indexed_reviews(path):
    return {(r["tier"], r["id"], r["arm"]): r for r in read(path)["rows"]} if path.exists() else {}


def judged(row):
    return {k: row[k] for k in ("caseId", "correct", "supported", "adjudicated")} | {
        "reason": row["judgment"]["reason"]
    }


def data(series, tmp):
    if series == "native":
        built = tmp / "office"
        native = LAB / "native"
        manifest = import_native(native / "originals", built)
        snapshot = read(NATIVE / "packet-audit.json")
        assert all(x["sha256"] == manifest["originals"][name]["sha256"] for name, x in snapshot["originals"].items())
        catalog = {"native": lines(built / "corpus")}
        gold = {r["id"]: set(map(coord, r["requiredSnapshotLines"])) for r in snapshot["queries"]}
        families = {i: "native" for i in gold}
        readers = {}
    else:
        base = {"fresh": LAB, "line-transfer": LAB / "autolink", "prior": ROOT / "demo/row_header_trial"}[series]
        dirs = sorted((base / "fixture").glob("*/gold.json"))
        gold, readers, catalog, families = {}, {}, {}, {}
        for g in dirs:
            folder = g.parent
            docdir = folder / "originals"
            docs = lines(docdir)
            q = gold_for(folder, docs)
            gold.update(q)
            families.update(dict.fromkeys(q, folder.name))
            catalog[folder.name] = docs
            readers[folder.name] = TableLineOpener(docdir, folder.name)
    root = {"prior": PRIOR, "fresh": OUT, "native": NATIVE, "line-transfer": OUT / "line-transfer"}[series]
    adaptive = series in {"fresh", "line-transfer"}
    packet_by_id = {p["id"]: p for p in read(root / "packets.json") if p["arm"] == "current"} if not adaptive else {}
    # Freeze the three initial coordinate reports. Fresh historical reviews arrived later and are
    # compared separately in witness-regrade-drift.json, without revising those earlier records.
    base_scores = indexed_reviews(root / "reviews.json") if series in ("prior", "native") else {}
    line_dir = root if series == "line-transfer" else OUT / "line-open" / series
    scores = indexed_reviews(line_dir / "reviews.json")
    openings = (
        {(r["tier"], r["id"]): r["openings"] for r in read(line_dir / "openings.json")}
        if (line_dir / "openings.json").exists()
        else {}
    )
    results = []
    for tier in ("luna", "sol"):
        entries = read(root / tier / ("traces.json.gz" if adaptive else "answers.json"))
        for entry in sorted((e for e in entries if e["arm"] == "current"), key=lambda e: e["id"]):
            qid = entry["id"]
            plain = entry["answer"]
            f = families[qid]
            docs = catalog[f]
            need = gold[qid]
            seen, delivered = verified_visible(entry["searches"] if adaptive else [packet_by_id[qid]], docs)
            original, refs = literal(plain, docs, seen)
            new, receipts = header_coords(
                series, readers.get(f), plain, delivered, seen, docs, openings.get((tier, qid))
            )
            enhanced = original | new
            missing = need - original
            after = need - enhanced

            item = dict(
                tier=tier,
                id=qid,
                family=f,
                answer=plain,
                answerSHA256=hashlib.sha256(plain.encode()).hexdigest(),
                recognized=refs,
                required=detail(need, docs),
                missingLiteral=fmt(missing),
                missingWithHeaders=fmt(after),
                missingFromDelivered=fmt(need - seen),
                added=detail(new - original, docs),
                linksCount=len(receipts),
                literalFull=not missing,
                withHeadersFull=not after,
            )
            if qid == "W08":
                # Independent sensitivity check for the scope claim only. Keep the primary endpoint fixed.
                d = "boston-logan.md"
                heading = docs[d][0]
                assert "NOAA monthly climate normals, 1991–2020" in heading
                item["scopeAlternative"] = {
                    "fact": "A monthly climate normal cannot establish the observed temperature on July 4, 2015.",
                    "alternateWitness": detail({(d, 1)}, docs),
                    "literalHasTitle": (d, 1) in original,
                    "withHeadersHasTitle": (d, 1) in enhanced,
                    "literalCanonicalFactMissing": bool(need - original),
                    "withHeadersCanonicalFactMissing": bool(need - enhanced),
                    "numericJulyClaimStillRequiresItsOwnRowAndHeader": True,
                }
            if qid == "G08":
                # A post-hoc alternative for Ghana itself: independently inventory all Ghana records in the snapshot.
                # Require both the column labels and every Ghana observation to have been explicitly cited.
                d = "africa.md"
                header = next(
                    n for n, line in enumerate(docs[d], 1) if line.startswith("| Country | Continent | Year |")
                )
                ghana = [(n, table_cells(line)) for n, line in enumerate(docs[d], 1) if line.startswith("| Ghana |")]
                assert [int(c[2]) for _, c in ghana] == list(range(1952, 2008, 5))
                equivalent = {(d, n) for n, _ in ghana} | {(d, header)}
                item["tableAlternative"] = {
                    "fact": "The Ghana observations cover 1952 through 2007 at five-year intervals and skip 2003.",
                    "scope": "All Ghana records in this verified file. The global sampling policy is a separate claim.",
                    "coordinates": fmt(equivalent),
                    "literalIncludesAll": equivalent <= original,
                    "withHeadersIncludesAll": equivalent <= enhanced,
                    "answerStatesFiveYearCadence": bool(re.search(r"five[- ]year|five years|fifth year", plain, re.I)),
                }
            item["blind"] = {}
            for arm, src in [("current", base_scores), ("literal", scores), ("with_headers", scores)]:
                if (tier, qid, arm) in src:
                    item["blind"][arm] = judged(src[tier, qid, arm])
            results.append(item)
    return results


def summarize(rows):
    counter = Counter()
    for row in rows:
        lit, hdr = row["literalFull"], row["withHeadersFull"]
        counter["answers"] += 1
        counter["allWitnessesDelivered"] += not row["missingFromDelivered"]
        counter["literalAllWitnesses"] += lit
        counter["withHeadersAllWitnesses"] += hdr
        counter["exactWitnessGains"] += hdr and not lit
        counter["exactWitnessLosses"] += lit and not hdr
        counter["rowsWithAbbreviatedRanges"] += any(r["abbreviated"] for r in row["recognized"])
        counter["rowsWithAtLeastOneInvisibleRange"] += any(not r["completeRangeVisible"] for r in row["recognized"])
        if equivalent := row.get("tableAlternative"):
            counter["fullRecordAlternativesAudited"] += 1
            counter["availableEquivalentOutsideLiteralWitness"] += equivalent["literalIncludesAll"] and not lit
            counter["availableEquivalentOutsideExpandedWitness"] += equivalent["withHeadersIncludesAll"] and not hdr
            counter["claimedEquivalentOutsideLiteralWitness"] += (
                equivalent["literalIncludesAll"] and not lit and equivalent["answerStatesFiveYearCadence"]
            )
            counter["claimedEquivalentOutsideExpandedWitness"] += (
                equivalent["withHeadersIncludesAll"] and not hdr and equivalent["answerStatesFiveYearCadence"]
            )
        if side := row.get("scopeAlternative"):
            counter["scopeAlternativesAudited"] += 1
            counter["qualifiedScopeFactOnlyByAlternativeLiteral"] += (
                side["literalHasTitle"] and side["literalCanonicalFactMissing"]
            )
            counter["qualifiedScopeFactOnlyByAlternativeWithHeaders"] += (
                side["withHeadersHasTitle"] and side["withHeadersCanonicalFactMissing"]
            )
        judge = row["blind"]
        if "literal" in judge and "with_headers" in judge:
            a, b = judge["literal"], judge["with_headers"]
            counter["lineRegradedPairs"] += 1
            counter["blindFullDespiteMissingLiteralWitness"] += a["supported"] and not lit
            counter["blindFullDespiteMissingExpandedWitness"] += b["supported"] and not hdr
            counter["blindGains"] += b["supported"] and not a["supported"]
            counter["blindLosses"] += a["supported"] and not b["supported"]
            counter["factualFlipsSameClaims"] += a["correct"] != b["correct"]
            counter["supportFlipsIdenticalCitedCoordinates"] += (a["supported"] != b["supported"]) and not row["added"]
            counter["gradersAgreeWithLiteralWitnesses"] += a["supported"] == lit
            counter["gradersAgreeWithExpandedWitnesses"] += b["supported"] == hdr
        if "literal" in judge and "current" in judge:
            c, a = judge["current"], judge["literal"]
            counter["historicalLiteralSupportDifferencesSameAnswer"] += c["supported"] != a["supported"]
            counter["historicalLiteralFactualDifferencesSameAnswer"] += c["correct"] != a["correct"]
    return dict(counter)


def publish(path, content, verify):
    encoded = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    if verify:
        assert path.read_text() == encoded, path
    elif not path.exists() or path.read_text() != encoded:
        path.write_text(encoded)


def historical_drift():
    out = {}
    for series, root in (("prior", PRIOR), ("fresh", OUT), ("native", NATIVE)):
        original = indexed_reviews(root / "reviews.json")
        replay = indexed_reviews(OUT / "line-open" / series / "reviews.json")
        comparisons, flags = 0, []
        for (tier, qid, arm), then in sorted(original.items()):
            if arm != "current":
                continue
            now = replay[tier, qid, "literal"]
            comparisons += 1
            assert then["caseId"] == now["caseId"], (series, tier, qid)
            if then["supported"] != now["supported"] or then["correct"] != now["correct"]:
                flags.append({"tier": tier, "id": qid, "original": judged(then), "replayed": judged(now)})
        out[series] = {"sameCaseIdCompared": comparisons, "differences": flags}
    return {
        "comparisons": out,
        "interpretation": "Identical anonymized candidate, evidence and answer key. "
        "The prior study later clarified that unrequested explanations were optional. "
        "Factual or support reversals here cannot be attributed to extra evidence.",
        "nativeCoordinateScope": "The native witness audit rebuilds the projections from original Office "
        "files and verifies their hashes. Its physical target rows and governing header band use the "
        "sealed packet audit's mappings of the pre-registered Office questions.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--series",
        nargs="+",
        choices=("prior", "fresh", "native", "line-transfer"),
        default=("prior", "fresh", "native", "line-transfer"),
    )
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    # Accepted syntax and explicit refusals do not rely on answer keys or known question numbers.
    docs = {"t.md": ["a", "b", "c", "d"], "v.md": ["z"]}
    visible = {("t.md", 1), ("t.md", 2), ("t.md", 3), ("v.md", 1)}
    for phrase, expected in (
        ("[t.md:L1, L3]", {("t.md", 1), ("t.md", 3)}),
        ("(t.md, lines 1–2; v.md:L1)", {("t.md", 1), ("t.md", 2), ("v.md", 1)}),
        ("[t.md:L1]. Elsewhere L2", {("t.md", 1)}),
        ("[t.md:L1-L4]", set()),
        ("[t.md:L3-L1]", set()),
        ("(t.md, lines 1–1 and 2–3)", {("t.md", 1), ("t.md", 2), ("t.md", 3)}),
        ("(t.md, lines 1–1 and 2–3 units)", {("t.md", 1)}),
        ("[dir/t.md:L1]", set()),
        ("[T.md:L1]", set()),
        ("[L1, L2]", set()),
    ):
        assert literal(phrase, docs, visible)[0] == expected, phrase
    with tempfile.TemporaryDirectory(prefix="fli-witness-audit-") as tmp:
        for series in args.series:
            rows = data(series, Path(tmp))
            report = {
                "format": 1,
                "series": series,
                "metric": (
                    "All unique pre-registered witness lines in the union of recognized, fully delivered line "
                    "references, with and without headers opened from those references."
                ),
                "limits": [
                    "Does not score factual correctness, arithmetic, extra claims, or claim-level citation placement.",
                    "An entire cited span must be visible. Abbreviated continuations require explicit L numbers "
                    "in the same brackets with an unambiguous preceding file. No nearest-file, filename-only, "
                    "or fuzzy source matching.",
                    "A source witness can be sufficient without being necessary. A separate post-hoc W08 check "
                    "recognizes the station title for the scope claim only. It cannot support the temperature. "
                    "Other semantic equivalents are not enumerated exhaustively.",
                    "Coordinate coverage can only increase when adding visible headers. Graded support and "
                    "accuracy can still fluctuate. Historical and replay reviewers may use different instructions "
                    "or context.",
                ],
                "overall": summarize(rows),
                "byModel": {m: summarize([r for r in rows if r["tier"] == m]) for m in ("luna", "sol")},
                "rows": rows,
            }
            if series == "line-transfer":
                report["limits"].append(
                    "G08 separately checks a post-hoc country-specific alternative using "
                    "the header and all 12 Ghana rows. A global dataset policy requires more."
                )
            if series == "line-transfer":
                report["limits"][1] = (
                    "An entire cited span must be visible. A short range inherits an exact "
                    "filename only inside the same citation. A bare numeric range requires an "
                    "explicit preceding ‘lines’ label and a citation delimiter."
                )
            publish(OUT / f"witness-{series}.json", report, args.verify)
            print(series, json.dumps(report["overall"]))
        if len(set(args.series)) == 4:
            publish(OUT / "witness-regrade-drift.json", historical_drift(), args.verify)


if __name__ == "__main__":
    main()
