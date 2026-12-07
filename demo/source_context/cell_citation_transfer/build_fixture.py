"""Build the three native workbooks, fixed questions and original-source evaluation key."""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter, range_boundaries

from fli_demo.file_library_import import build

HERE = Path(__file__).resolve().parent

# Values in the four observation periods are followed by literal arithmetic differences
# in the published columns. Each pair of native columns is the pair of leaf measures below.
KILN = {
    "file": "kiln-shifts.xlsx",
    "sheet": "Firing checks",
    "key": 1,
    "band": (3, 4),
    "last": 27,
    "title": "Firing checks — tray inspections and changes between inspections",
    "published": "Publication date: May 18, 2026",
    "keyLabel": "Kiln",
    "dates": (
        "April 12, 2025",
        "April 26, 2025",
        "April 12, 2026",
        "April 26, 2026",
        "April 12, 2025 to April 12, 2026",
        "April 26, 2025 to April 26, 2026",
    ),
    "layout": (0, 1, 2, 3, (0, 2), (1, 3)),
    "leaves": ("Accepted trays", "Rework trays"),
    "examples": {
        10: ("Bronze Fin", [(42, 12), (53, 9), (36, 4), (59, 2)]),
        17: ("Cloud Rim", [(61, 2), (71, 14), (67, 5), (69, 0)]),
        25: ("Dune Crest", [(24, 13), (37, 9), (39, 4), (39, 1)]),
    },
    "names": ("Cobalt", "Garnet", "Porcelain", "Copper", "Jasper", "Flint"),
    "suffixes": ("Leaf", "Bowl", "Glaze", "Petal"),
}
SEEDS = {
    "file": "seed-intake.xlsx",
    "sheet": "Accession ledger",
    "key": 1,
    "band": (4, 6),
    "last": 31,
    "title": "Accession ledger — packets by seed collection and count date",
    "published": "Release date: October 2, 2025",
    "keyLabel": "Seed collection",
    "dates": (
        "September 3, 2024",
        "September 3, 2025",
        "September 19, 2025",
        "September 3, 2024 to September 3, 2025",
        "September 3, 2025 to September 19, 2025",
        "September 19, 2024",
        "September 19, 2024 to September 19, 2025",
    ),
    "layout": (0, 1, 2, (0, 1), (1, 2), 3, (3, 2)),
    "leaves": ("Shelved packets", "Quarantined packets"),
    "groups": (
        ("B4:G4", "On-hand accession packets"),
        ("H4:K4", "Change in accession packet counts"),
        ("L4:M4", "On-hand accession packets"),
        ("N4:O4", "Change in accession packet counts"),
    ),
    "examples": {
        13: ("Tarn Willow", [(180, 12), (166, 18), (172, 11), (158, 6)]),
        20: ("Arden Flax", [(94, 4), (106, 7), (102, 5), (93, 8)]),
        28: ("Ochre Finch", [(124, 9), (123, 1), (144, 0), (137, 4)]),
    },
    "names": ("Harrier", "Crag", "Moss", "Canal", "Violet", "Alpine", "Slate"),
    "suffixes": ("Cress", "Reed", "Clover", "Spur"),
}
PORT = {
    "file": "harbor-times.xlsx",
    "sheet": "Berth turnaround",
    "key": 2,
    "band": (5, 6),
    "last": 32,
    "title": "Harbour turnaround register — loading and unloading minutes by berth",
    "published": "Published: December 1, 2025",
    "keyLabel": "Berth",
    "dates": (
        "November 5, 2024",
        "November 5, 2025",
        "November 25, 2025",
        "November 25, 2024",
        "November 5, 2024 to November 5, 2025",
        "November 5, 2025 to November 25, 2025",
    ),
    "layout": (0, 1, 2, 3, (0, 1), (1, 2)),
    "leaves": ("Unloading minutes", "Loading minutes"),
    "examples": {
        12: ("Amber Reach", [(71, 68), (65, 74), (72, 61), (68, 64)]),
        21: ("Satin Quay", [(103, 82), (90, 91), (94, 86), (96, 78)]),
        29: ("Copper Narrows", [(54, 22), (56, 31), (49, 36), (50, 28)]),
    },
    "names": ("Osprey", "Cormorant", "Glass", "Silver", "Timber", "Opal", "Teal"),
    "suffixes": ("Inlet", "Landing", "Pier", "Lock"),
}

# These designated target addresses, expected values, and claim texts were authored
# independently of the retrieval hint/receipt implementation. Empty cell lists are
# explicit absences from the workbook's complete date column inventory.
CASES = (
    (
        "K01",
        KILN,
        "How many accepted trays does the firing ledger show for Bronze Fin on April 12, 2026?",
        [("F10", 36, "Bronze Fin had 36 accepted trays on April 12, 2026.")],
    ),
    (
        "K02",
        KILN,
        "For Dune Crest, give the accepted-tray counts on April 26, 2025 and April 26, 2026 separately.",
        [
            ("D25", 37, "Dune Crest had 37 accepted trays on April 26, 2025."),
            ("H25", 39, "Dune Crest had 39 accepted trays on April 26, 2026."),
        ],
    ),
    (
        "K03",
        KILN,
        "What rework-tray count was recorded at Cloud Rim on April 26, 2026?",
        [("I17", 0, "Cloud Rim had zero rework trays on April 26, 2026.")],
    ),
    (
        "K04",
        KILN,
        "What was the net change in accepted trays for Bronze Fin from April 12, "
        "2025 to April 12, 2026? Give the direction.",
        [("J10", -6, "The accepted-tray count for Bronze Fin decreased by 6 from April 12, 2025 to April 12, 2026.")],
    ),
    (
        "K05",
        KILN,
        "At Cloud Rim, what changes does the ledger show from April 26, 2025 to "
        "April 26, 2026 in accepted trays and in rework trays? Give direction for each.",
        [
            ("L17", -2, "Cloud Rim's accepted trays decreased by 2 from April 26, 2025 to April 26, 2026."),
            ("M17", -14, "Cloud Rim's rework trays decreased by 14 over the same interval."),
        ],
    ),
    ("K06", KILN, "How many rework trays were recorded at Dune Crest on April 25, 2026?", "April 25, 2026"),
    (
        "S01",
        SEEDS,
        "In the accession ledger, how many packets from Tarn Willow were quarantined on September 3, 2025?",
        [("E13", 18, "Tarn Willow had 18 quarantined packets on September 3, 2025.")],
    ),
    (
        "S02",
        SEEDS,
        "How many shelved packets did Arden Flax and Ochre Finch each have on September 19, 2025?",
        [
            ("F20", 102, "Arden Flax had 102 shelved packets on September 19, 2025."),
            ("F28", 144, "Ochre Finch had 144 shelved packets on September 19, 2025."),
        ],
    ),
    (
        "S03",
        SEEDS,
        "What changes does Tarn Willow show from September 3, 2024 to September 3, "
        "2025 in its shelved and quarantined packet counts? Give the direction of both.",
        [
            (
                "H13",
                -14,
                "From September 3, 2024 to September 3, 2025, Tarn Willow's shelved packet count decreased by 14.",
            ),
            ("I13", 6, "Tarn Willow's quarantined packet count rose by 6 over the same interval."),
        ],
    ),
    (
        "S04",
        SEEDS,
        "How did the shelved packet count for Arden Flax change from September 3, 2025 to September 19, 2025?",
        [("J20", -4, "Arden Flax's shelved packet count decreased by 4 from September 3 to September 19, 2025.")],
    ),
    (
        "S05",
        SEEDS,
        "For Ochre Finch, give the quarantined packet counts on September 19, 2024 and September 19, 2025.",
        [
            ("M28", 4, "Ochre Finch had 4 quarantined packets on September 19, 2024."),
            ("G28", 0, "Ochre Finch had zero quarantined packets on September 19, 2025."),
        ],
    ),
    ("S06", SEEDS, "How many packets from Arden Flax were shelved on September 10, 2025?", "September 10, 2025"),
    (
        "H01",
        PORT,
        "In the harbour register, how long did loading take at Copper Narrows on November 25, 2024?",
        [("J29", 28, "Loading at Copper Narrows took 28 minutes on November 25, 2024.")],
    ),
    (
        "H02",
        PORT,
        "At Satin Quay on November 5, 2025, how many minutes did unloading and loading each take?",
        [
            ("E21", 90, "Unloading took 90 minutes at Satin Quay on November 5, 2025."),
            ("F21", 91, "Loading took 91 minutes at Satin Quay on November 5, 2025."),
        ],
    ),
    (
        "H03",
        PORT,
        "What was the change in loading time at Amber Reach from November 5, 2024 to "
        "November 5, 2025? Say if it increased or decreased.",
        [("L12", 6, "Loading time at Amber Reach increased by 6 minutes from November 5, 2024 to November 5, 2025.")],
    ),
    (
        "H04",
        PORT,
        "How did unloading time at Copper Narrows change from November 5, 2025 to November 25, 2025?",
        [("M29", -7, "Unloading time at Copper Narrows decreased by 7 minutes from November 5 to November 25, 2025.")],
    ),
    (
        "H05",
        PORT,
        "Compare the loading times recorded for Amber Reach and Satin Quay on November 25, 2025. Give both in minutes.",
        [
            ("H12", 61, "Loading took 61 minutes at Amber Reach on November 25, 2025."),
            ("H21", 86, "Loading took 86 minutes at Satin Quay on November 25, 2025."),
        ],
    ),
    (
        "H06",
        PORT,
        "What loading time does the harbour register give for Satin Quay on November 15, 2025?",
        "November 15, 2025",
    ),
)


def original(spec, path):
    wb = Workbook()
    wb.properties.creator = "Local file-library evaluation"
    wb.properties.created = wb.properties.modified = datetime(2026, 12, 3, 0, 0)
    ws = wb.active
    ws.title = spec["sheet"]
    first, last = spec["band"]
    key = spec["key"]
    keyletter = get_column_letter(key)
    end = get_column_letter(key + 2 * len(spec["dates"]))

    def merged(ref, value):
        ws.merge_cells(ref)
        ws[ref.split(":")[0]] = value

    merged(
        f"A1:{end}1", f"Table with row headers in column {keyletter} and column headers in rows {first} through {last}"
    )
    merged(f"A2:{end}2", spec["title"])
    merged(f"{keyletter}{first}:{keyletter}{last}", spec["keyLabel"])
    if key == 2:
        merged(f"A{first}:A{last}", "Service division")
    for ref, title in spec.get("groups", ()):
        merged(ref, title)
    for i, stamp in enumerate(spec["dates"]):
        c = key + 2 * i + 1
        merged(f"{get_column_letter(c)}{last - 1}:{get_column_letter(c + 1)}{last - 1}", stamp)
        for j, leaf in enumerate(spec["leaves"]):
            ws.cell(last, c + j, value=leaf)
    for n in range(last + 1, spec["last"] + 1):
        seq = n - last - 1
        pre = spec["names"]
        label, snapshots = spec["examples"].get(
            n,
            (
                f"{pre[seq % len(pre)]} {spec['suffixes'][seq // len(pre)]}",
                [(20 + ((17 * seq + 13 * i) % 69), 1 + ((7 * seq + 3 * i) % 13)) for i in range(4)],
            ),
        )
        if key == 2:
            ws.cell(n, 1, value=f"Division {1 + seq % 4}")
        ws.cell(n, key, value=label)
        for i, lookup in enumerate(spec["layout"]):
            vals = (
                snapshots[lookup]
                if isinstance(lookup, int)
                else tuple(b - a for a, b in zip(snapshots[lookup[0]], snapshots[lookup[1]], strict=True))
            )
            for j, v in enumerate(vals):
                ws.cell(n, key + 1 + 2 * i + j, value=v)
    merged(f"A{spec['last'] + 3}:{end}{spec['last'] + 3}", spec["published"])
    ws.freeze_panes = f"{get_column_letter(key + 1)}{last + 1}"
    ws.column_dimensions[keyletter].width = 23
    for row in ws.iter_rows(min_row=first, max_row=last):
        for c in row:
            c.font = Font(name="Calibri", bold=True, color="FFFFFC")
            c.fill = PatternFill("solid", fgColor="28534A")
            c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[last - 1].height = 32
    with tempfile.TemporaryDirectory() as temp:
        raw = Path(temp) / "raw.xlsx"
        wb.save(raw)
        # openpyxl refreshes document modified time and ZIP member dates. Both are
        # presentation metadata; make them stable for an independent rebuild.

        with ZipFile(raw) as src, ZipFile(path, "w") as dst:
            for name in sorted(src.namelist()):
                data = src.read(name)
                if name == "docProps/core.xml":
                    data = re.sub(rb"(<dcterms:modified[^>]*>)[^<]+", rb"\g<1>2026-12-03T00:00:00Z", data)
                info = ZipInfo(name, (2026, 12, 3, 0, 0, 0))
                info.external_attr = 0o100644 << 16
                dst.writestr(info, data, compress_type=ZIP_DEFLATED)
    wb.close()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_fixture(where):
    raw = where / "originals"
    ev = where / "evaluation"
    raw.mkdir(parents=True)
    ev.mkdir()
    for book in (KILN, SEEDS, PORT):
        original(book, raw / book["file"])
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "published"
        build(raw, output)
        for name in ("corpus", "provenance"):
            shutil.copytree(output / name, where / name)
    questions, gold, targets = [], [], {}
    for idx, spec, query, wanted in CASES:
        book = spec["file"]
        doc = book + ".md"
        profile = json.loads((where / "provenance" / (doc + ".grid.json")).read_bytes())
        lines = (where / "corpus" / doc).read_text().splitlines()

        b = load_workbook(raw / book)
        ws = b[spec["sheet"]]

        def info(addr, sheet=ws):
            return {"anchor": addr, "text": str(sheet[addr.split(":")[0]].value)}

        first, last = spec["band"]

        def evidence(line_numbers, filename=doc, source_lines=lines):
            return [{"file": filename, "start": n, "end": n, "quote": source_lines[n - 1]} for n in line_numbers]

        claims, physical = [], []
        if isinstance(wanted, str):
            allrefs = sorted(
                {a for path in profile["columnPaths"].values() for a in path},
                key=lambda a: (range_boundaries(a)[1], range_boundaries(a)[0]),
            )
            assert all(wanted not in info(a)["text"] for a in allrefs)
            physical.append(
                {
                    "id": idx + "C1",
                    "absentDate": wanted,
                    "headers": [info(a) for a in allrefs],
                    "lines": list(range(first, last + 1)),
                }
            )
            claims.append(
                {
                    "id": idx + "C1",
                    "fact": (
                        f"This workbook has no observation on {wanted} for the requested row and measure. "
                        "The requested value cannot be established."
                    ),
                    "abstention": True,
                    "evidence": [],
                }
            )
        else:
            for j, (coord, expected, fact) in enumerate(wanted, 1):
                cell = ws[coord]
                assert cell.value == expected
                keycell = ws.cell(cell.row, spec["key"])
                heads = [info(k) for k in profile["columnPaths"][cell.column_letter]]
                ns = sorted({cell.row, *[range_boundaries(h["anchor"])[1] for h in heads]})
                physical.append(
                    {
                        "id": f"{idx}C{j}",
                        "value": str(expected),
                        "cell": coord,
                        "rowLabel": info(keycell.coordinate),
                        "headers": heads,
                        "lines": ns,
                    }
                )
                claims.append({"id": f"{idx}C{j}", "fact": fact, "evidence": evidence(ns)})
        b.close()
        q = {"id": idx, "question": query}
        questions.append(q)
        gold.append(
            {
                **q,
                "category": "missing observation date" if isinstance(wanted, str) else "dated worksheet value",
                "unanswerable": isinstance(wanted, str),
                "claims": claims,
            }
        )
        targets[idx] = {"workbook": book, "document": doc, "sheet": spec["sheet"], "claims": physical}
    save(ev / "questions.json", questions)
    save(ev / "gold.json", gold)
    originals = {p.name: digest(p) for p in sorted(raw.glob("*.xlsx"))}
    docs = {p.name: digest(p) for p in sorted((where / "corpus").glob("*.md"))}
    save(ev / "physical-targets.json", {"sourceSHA256": originals, "documents": docs, "questions": targets})
    save(
        ev / "manifest.json",
        {
            "study": "Fresh worksheet cell and date citation transfer",
            "documents": docs,
            "questionsSHA256": digest(ev / "questions.json"),
            "goldSHA256": digest(ev / "gold.json"),
            "originalSHA256": originals,
            "physicalTargetsSHA256": digest(ev / "physical-targets.json"),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--destination", type=Path, required=True, help="New directory, or an existing empty staging directory"
    )
    a = parser.parse_args()
    if a.destination.exists() and any(a.destination.iterdir()):
        parser.error("Choose an empty destination")
    build_fixture(a.destination)
