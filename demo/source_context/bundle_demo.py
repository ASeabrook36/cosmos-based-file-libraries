"""Package and verify the offline comparison, scorecards and original Office files for sharing."""

import argparse
import hashlib
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from build_showcase import HERE, OUTPUT, PANELS, RECORDS, ROOT

COMPARISON = RECORDS / "local-source-context-comparison-20261203.json"
PACK = ROOT / "output/file-library-demo.zip"
INDEX = "file-manifest.json"
HTML = "output/source-context-demo.html"
README = """File-library retrieval demonstration

Open output/source-context-demo.html in a browser after extracting the whole ZIP.
It works offline. Select a library, model, two methods and a question. Use
Show a correction or Show a regression to jump to an answer that changed.
Click a citation to see exactly which original lines the assistant had seen.
The results table shows fully supported answers, fact accuracy, time and tokens.

Start with the Census worksheet example C03. The two different periods in
the original columns give South Dakota gains of 7,984 and 48,438 people.
Compare the two Rochesters shows the fresh FY2022 workbook challenge. Both
models missed the relevant rows with passages and then correctly reported
Minnesota at $133 and New York at $114 when given the matching original rows.
Across 12 fresh travel questions run twice, fully supported answers rose from
10 to 22 of 24 on the larger model and from 10 to 18 on the smaller model.
With up to four successful searches or tool calls on the same questions,
the larger model answered all 12 with either interface. The smaller model
improved from 7 to 11 and needed 16 attempted calls across the 12 questions,
down from 26. In the viewer select Agents working across four GSA editions
and question E06 to see how each assistant recovered both rates for ZIP 68046.
Get matching rows in one search shows a ZIP with competing records. For a
policy example choose Reserve policy library, GPT-6-Luna, Z06, Run 1. Then
try Field and theatre rules, H08, Run 1, with Passage search and Automatic
context. With added headings, the model stopped searching too soon. Opening
a section or checking the register shows what agents actually chose to do.

In Office cases the source drawer gives the worksheet and cells or the Word
location. The pinned original Office files are in originals/. The records/
directory contains the verified scorecards linked by the viewer. Studies use
related attempts on deliberately difficult cases. Their results apply to
these particular file types and questions. All work used local retrieval and the
included Codex allowance. Azure spend was zero.

The public source inventory and the IANA distribution notice are in sources/.
Synthetic operating policies in the viewer were created for these experiments.
SHA-256 digests and file sizes for the entire bundle are in file-manifest.json.
Where an archived scorecard included personal account usage, its distributed
copy keeps the full trial evidence and gives the original file's SHA-256.

To try the worksheet layout yourself, open storage/README.md. From the
extracted storage directory run this command with SQLite 3.38 or later.

    sqlite3 worksheet-cells.sqlite < south-dakota.sql

It reads the actual database for six original Census workbooks and prints
both South Dakota cells, their different date ranges, workbook title and
release date. The original XLSX files and a standalone checker are included.
Each row points to its worksheet revision's shared title, headers and dates.
Across six workbooks the two storage layouts reproduced all 342 rows and 4,731
cell positions. Storing the headers once reduced serialized index records
from 659,092 to 199,389 bytes. The first row lookup reads three items, and
the next can reuse the cached header and read two. These are local measures.

To connect a local MCP client directly to the extracted six-workbook
database, run this from the top of the extracted folder and copy the
printed server entry into your client.

    python3 storage/mcp_reader.py --client-config

The portable tool reads an exact workbook, row label and optional columns
with Python's standard library. See storage/MCP.md for a sample request.

The Census earlier-edition comparison isolates a separate design choice.
Selecting the row and its headers raised fully supported answers from 4/24
to 24/24 on the larger model and from 4/24 to 12/24 on the smaller one.
Placing each value next to its printed dates moved the smaller model to 17/24.
Among its 24 paired attempts, eight improved and three regressed. One search
for an annual change in Mississippi highlighted the cumulative loss while
omitting the annual gain. Open Population across earlier Census editions, question E05, for
the actual answers. Fully supported answers require correct facts, original
evidence the assistant actually received and no material unsupported extras.

The synthetic box-office workbook goes further, distinguishing March 1,
March 4 and March 31 in the same year. Choose “Distinguish two March reporting
periods” to compare 318 tickets sold on one day with an annual change of
minus 2 tickets. The smaller model answered all 12 questions factually
correctly with exact period matching. All three methods scored 11/12 for
full citation support. One pair of equivalent row-only citations received
different blind grades. The original ledger is in originals/box-office/.
"""

ADDITIONAL_RECORDS = [
    "local-census-stored-worksheet-mcp",
    "local-census-portable-worksheet-mcp",
    "local-census-worksheet-store",
    "local-context-earlier-census-evidence",
    "local-context-earlier-census-native-bindings",
    "local-context-earlier-census-shorthand",
    "local-context-edition-transfer-evidence",
    "local-context-edition-transfer-shorthand",
    "local-context-native-table-scope-replay",
    "local-context-precise-date-transfer",
    "local-context-precise-date-xml",
    "local-context-period-answer-audit",
    "local-context-period-citation-sensitivity",
    "local-precise-worksheet-dates",
    "local-context-tradeoffs",
    "local-native-historical-gsa-mcp-analysis",
    "local-native-historical-gsa-mcp-replay",
]


def verify_storage(read):
    receipt = json.loads(read("storage/receipt.json"))["verifiedExport"]
    portable = json.loads(read("records/local-census-portable-worksheet-mcp-20261203.json"))
    for name in ("mcp_reader.py", "verify_store.py", "worksheet-cells.sqlite", "receipt.json", "south-dakota.sql"):
        if sha(read("storage/" + name)) != portable["assets"][name]:
            raise ValueError("Portable MCP asset differs from its qualification: " + name)
    for field, name in (("database", "worksheet-cells.sqlite"), ("sql", "south-dakota.sql")):
        data = read("storage/" + name)
        if receipt[field] != {"sha256": sha(data), "bytes": len(data)}:
            raise ValueError("Worksheet storage export differs from its receipt: " + name)
    for name, spec in receipt["workbooks"].items():
        group = "earlier-census" if name.startswith("NST-") else "census"
        if sha(read(f"originals/{group}/{name}")) != spec["workbookSHA256"]:
            raise ValueError("Worksheet store's original workbook differs: " + name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def public_record(raw):
    card = json.loads(raw)
    removed = False
    for block, keys in (
        ("quotaGuard", ("accountWideMeterByTierAndArm",)),
        ("privateReceipts", ("accountMeterStart", "accountMeterAfterAllReviews")),
    ):
        for key in keys:
            if key in card.get(block, {}):
                del card[block][key]
                removed = True
    if removed:
        card["originalRecordSHA256"] = sha(raw)
        return (json.dumps(card, ensure_ascii=False, indent=2) + "\n").encode()
    return raw


class Payload(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.data = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "study-data":
            self.inside = True

    def handle_data(self, data):
        if self.inside:
            self.data = json.loads(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = False


def allowed_name(name):
    p = PurePosixPath(name)
    return bool(p.parts) and not p.is_absolute() and ".." not in p.parts and "\\" not in name and str(p) == name


def verified_viewer(html, summary, read_file, *, partial=False):
    parser = Payload()
    parser.feed(html.decode())
    dataset = parser.data
    if not dataset or not dataset["panels"]:
        raise ValueError("Missing offline study data")
    expected = {p[0] for p in PANELS}
    panels = {p["key"]: p for p in dataset["panels"]}
    if set(panels) != set(summary["studies"]) or (not partial and set(panels) != expected):
        raise ValueError("Study inventory differs")
    original_files = 0
    for docs in dataset["libraries"].values():
        for name, doc in docs.items():
            literal = "\n".join(doc["lines"]).encode()
            if doc["sha"] not in (sha(literal), sha(literal + b"\n")):
                raise ValueError("Embedded original text differs from its source digest: " + name)
            if doc["locations"] and len(doc["locations"]) != len(doc["lines"]):
                raise ValueError("Native source addresses differ from the original line count: " + name)
            original_files += 1
    count = 0
    for key, p in panels.items():
        signature = summary["studies"][key]
        raw = read_file("records/" + p["record"])
        if sha(raw) != p["sha"]:
            archived = (RECORDS / p["record"]).read_bytes()
            if sha(archived) != p["sha"] or public_record(archived) != raw:
                raise ValueError("Distributed scorecard differs from the original trials in " + key)
        if p["sha"] != signature["sha"] or p["scores"] != signature["scores"]:
            raise ValueError("Scorecard differs for " + key)
        card = json.loads(raw)
        original = {
            (r["model"], r.get("arm", r.get("method", r.get("config"))), r["id"], r.get("repeat", 1)): r
            for r in card["trials"]
        }
        if len(original) != len(p["trials"]) or len(original) != len(card["trials"]):
            raise ValueError("Duplicate or missing answers in " + key)
        for r in p["trials"]:
            source = original.pop((r["model"], r["method"], r["id"], r["repeat"]))
            if r["answer"] != source["answer"] or r["usage"] != source["usage"]:
                raise ValueError("Published answer or accounting differs in " + key)
            for action in r["actions"]:
                for ref in action["refs"]:
                    match = re.fullmatch(r"(.+):L(\d+)(?:[-–]L?(\d+))?", ref)
                    if not match:
                        raise ValueError("Could not read original citation " + str(ref))
                    corpus = dataset["libraries"][p["cohort"]]
                    a, b = int(match[2]), int(match[3] or match[2])
                    if match[1] not in corpus or not 1 <= a <= b <= len(corpus[match[1]]["lines"]):
                        raise ValueError("Tool returned nonexistent original citation " + ref)
        count += len(p["trials"])
    return {
        "panels": len(panels),
        "answers": count,
        "questionEntries": sum(len(p["questions"]) for p in panels.values()),
        "verifiedSourceEntries": original_files,
    }


def sources(gsa, editions):
    files = {}
    index = {}
    native = HERE / "libraries/native-travel/provenance/sources.json"
    files["sources/gsa.json"] = native.read_bytes()
    for name, spec in json.loads(files["sources/gsa.json"])["files"].items():
        data = (gsa / name).read_bytes()
        if sha(data) != spec["sha256"]:
            raise ValueError("The GSA original differs: " + name)
        files["originals/gsa/" + name] = data
    if editions:
        source_list = HERE / "public_rates/edition_transfer/provenance/originals.json"
        files["sources/historical-editions.json"] = source_list.read_bytes()
        for name, spec in json.loads(source_list.read_bytes()).items():
            data = (editions / name).read_bytes()
            if sha(data) != spec["sha256"]:
                raise ValueError("Historical edition digest differs: " + name)
            files["originals/historical-editions/" + name] = data
    census = HERE / "libraries/census"
    for source in sorted((census / "originals").glob("*.xlsx")):
        data = source.read_bytes()
        meta = json.loads((census / "provenance" / (source.name + ".md.grid.json")).read_bytes())
        if sha(data) != meta["workbookSHA256"]:
            raise ValueError("The Census original differs: " + source.name)
        files["originals/census/" + source.name] = data
        index[source.name] = {"originalSHA256": sha(data), "sheet": meta["worksheet"]}
    files["sources/census.json"] = json.dumps(index, indent=2).encode()
    earlier = HERE / "public_census/earlier_editions"
    census_sources = (earlier / "provenance/sources.json").read_bytes()
    files["sources/earlier-census.json"] = census_sources
    for name, metadata in json.loads(census_sources).items():
        original = name.endswith(".xlsx")
        data = (earlier / ("originals" if original else "validation") / name).read_bytes()
        if sha(data) != metadata["sha256"]:
            raise ValueError("Earlier Census original or verification file differs: " + name)
        files[("originals/earlier-census/" if original else "sources/earlier-census-checks/") + name] = data
    files["sources/SOURCES.md"] = (
        b"# Original sources in this package\n\n"
        b"The U.S. General Services Administration publishes the fiscal-year rate, ZIP and meal-breakdown files. "
        b"The GSA inventory lists the original names and download hashes. [Official rate files]"
        b"(https://www.gsa.gov/travel/per-diem-rates/per-diem-rate-files)\n\n"
        b"The U.S. Census Bureau publishes the state population estimates and change-and-ranking workbooks. "
        b"The original spreadsheets retain the merged column headings, data rows and release lines. "
        b"[Vintage 2024](https://www.census.gov/newsroom/press-kits/2024/"
        b"national-state-population-estimates.html), [Vintage 2025](https://www.census.gov/newsroom/"
        b"press-kits/2026/national-state-population-estimates.html)\n\n"
        b"The earlier Census inventory includes its two native XLSX publications and the independent state datasets. "
        b"[Downloads and original hashes](earlier-census.json)\n\n"
        b"The IANA inventory lists the named upstream time-zone releases and hashes. Its LICENSE file is included. "
        b"[IANA time-zone database](https://www.iana.org/time-zones)\n\n"
        b"The other operating-policy documents were written as synthetic test cases. "
        b"The viewer links to the original lines supplied to each recorded assistant session.\n"
    )
    for path in sorted((HERE / "public_rates/originals").glob("*.xlsx")):
        data = path.read_bytes()
        certified = json.loads((HERE / "public_rates/provenance" / (path.stem + ".json")).read_bytes())
        if sha(data) != certified["workbookSHA256"]:
            raise ValueError("The historical rate workbook differs: " + path.name)
        files["originals/historical-rates/" + path.name] = data

    for name in ("LICENSE", "sources.json"):
        files["sources/iana-" + name] = (HERE / "libraries/iana/provenance" / name).read_bytes()
    return files


def verify_zip(path, *, partial=False):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or not all(allowed_name(k) for k in names):
            raise ValueError("Duplicate or invalid bundle path")
        manifest = json.loads(archive.read(INDEX))
        if set(manifest["files"]) != set(names) - {INDEX}:
            raise ValueError("File list differs")
        for name, m in manifest["files"].items():
            data = archive.read(name)
            if len(data) != m["bytes"] or sha(data) != m["sha256"]:
                raise ValueError("File integrity check failed: " + name)
            if name.startswith("records/"):
                if any(
                    marker in data
                    for marker in (
                        b'"accountWideMeterByTierAndArm"',
                        b'"usedPercent"',
                        b'"accountMeterStart"',
                        b'"accountMeterAfterAllReviews"',
                    )
                ):
                    raise ValueError("Account meter included in public scorecard: " + name)
                if (
                    b'"originalRecordSHA256"' in data
                    and public_record((RECORDS / Path(name).name).read_bytes()) != data
                ):
                    raise ValueError("Distributed record differs from its archived source: " + name)
        summary = json.loads(archive.read("records/" + COMPARISON.name))
        counts = verified_viewer(archive.read(HTML), summary, archive.read, partial=partial)
        verify_storage(archive.read)
        if counts != manifest["viewer"]:
            raise ValueError("Viewer differs from manifest")
    return {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": sha(path.read_bytes()),
        "files": len(names),
        **counts,
    }


def build(gsa, target, partial, editions=None):
    summary = json.loads(COMPARISON.read_bytes())
    if "editions" in summary["studies"] and not editions:
        raise ValueError("Provide --edition-originals for the new GSA office files")
    files = sources(gsa, editions)
    if "period-answers" in summary["studies"]:
        folder = HERE / "period_transfer"
        original = (folder / "attendance.xlsx").read_bytes()
        source_check = json.loads((RECORDS / "local-context-precise-date-transfer-20261203.json").read_bytes())
        if sha(original) != source_check["inputs"]["attendance.xlsx"]:
            raise ValueError("The box-office challenge original differs from its source audit")
        files["originals/box-office/attendance.xlsx"] = original
        files["sources/SOURCES.md"] += (
            b"\nThe Attendance workbook is a synthetic box-office ledger authored for the calendar-date challenge.\n"
        )
        record = RECORDS / "local-context-period-answers-evidence-20261203.json"
        files["records/" + record.name] = record.read_bytes()
    files[HTML] = OUTPUT.read_bytes()
    files["START HERE.txt"] = README.encode()
    files["storage/worksheet-cells.sqlite"] = (PACK.parent / "worksheet-cells.sqlite").read_bytes()
    files["storage/receipt.json"] = (RECORDS / "local-census-standalone-store-20261203.json").read_bytes()
    for name in ("README.md", "south-dakota.sql", "verify_store.py", "MCP.md", "mcp_reader.py"):
        files["storage/" + name] = (HERE / "standalone_store" / name).read_bytes()
    files["records/" + COMPARISON.name] = COMPARISON.read_bytes()
    for stem in ADDITIONAL_RECORDS:
        record = RECORDS / (stem + "-20261203.json")
        files["records/" + record.name] = public_record(record.read_bytes())
    for panel in summary["studies"].values():
        original = RECORDS / panel["record"]
        files["records/" + original.name] = public_record(original.read_bytes())
        sensitivity = original.with_name(original.name.replace("-20261203", "-contiguous-20261203"))
        if sensitivity.is_file():
            data = sensitivity.read_bytes()
            if json.loads(data)["primarySHA256"] != panel["sha"]:
                raise ValueError("Citation sensitivity references a different original")
            files["records/" + sensitivity.name] = data
    counts = verified_viewer(files[HTML], summary, files.__getitem__, partial=partial)
    manifest = {
        "schema": "fli.offline-demonstration.v1",
        "viewer": counts,
        "files": {k: {"bytes": len(v), "sha256": sha(v)} for k, v in sorted(files.items())},
    }
    files[INDEX] = (json.dumps(manifest, indent=2) + "\n").encode()
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        assembled = Path(tmp) / target.name
        with ZipFile(assembled, "w", compression=ZIP_DEFLATED, compresslevel=8) as archive:
            for name, data in sorted(files.items()):
                if not allowed_name(name):
                    raise ValueError("Invalid bundle member " + name)
                if name.startswith("records/") and re.search(
                    rb"/(?:Users|home)/[^/]+/|/private/tmp/|sk-(?:proj-)?[A-Za-z0-9_-]{40,}", data
                ):
                    raise ValueError("Machine-local field found in a public scorecard: " + name)
                info = ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
                info.external_attr = 0o100644 << 16
                archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=8)
        receipt = verify_zip(assembled, partial=partial)
        os.replace(assembled, target)
    return receipt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gsa-originals", type=Path)
    ap.add_argument("--edition-originals", type=Path)
    ap.add_argument("--output", type=Path, default=PACK)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--partial", action="store_true", help="Allow an incomplete preview in a separate file")
    args = ap.parse_args()
    if args.partial and args.output.resolve() == PACK:
        ap.error("Choose a separate output file for a preview")
    if not args.verify and not args.gsa_originals:
        ap.error("Provide --gsa-originals when building")
    out = (
        verify_zip(args.output, partial=args.partial)
        if args.verify
        else build(args.gsa_originals, args.output, args.partial, args.edition_originals)
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
