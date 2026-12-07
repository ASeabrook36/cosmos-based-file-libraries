"""Read native spreadsheets only, then persist results before opening independent annotations."""

import argparse
import gzip
import io
import json
import time
import zipfile
from collections import Counter, defaultdict
from itertools import chain

import openpyxl

from demo.library_transfer.workspace_build.intake import digest, native_header_rows, wire

from .policy import NativeSheet
from .selection import ARCHIVE, CACHE, OUT

TEMP = CACHE / "statsheets-merge"
FORMS = OUT / "original-review"


def axis_map(nonempty):
    """Original coordinate (1-based) to compressed coordinate (0-based)."""
    result = {}
    blank = 0
    for i in range(1, max(nonempty, default=0) + 1):
        blank = 0 if i in nonempty else blank + 1
        if blank <= 2:
            result[i] = len(result)
    return result


def current(sheet):
    byrow = defaultdict(list)
    for c in sheet._cells.values():
        if c.value is not None:
            byrow[c.row].append(c)
    return native_header_rows(sheet, byrow)


def read_row_record(entry, data):
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
    ws = wb[entry["sheet_name"]]
    native = NativeSheet(ws)
    wraw = openpyxl.load_workbook(io.BytesIO(data), data_only=False, keep_links=False)
    existing = current(wraw[ws.title])
    wraw.close()
    eligible_rows = {
        r
        for (r, c), cell in native.cells.items()
        if cell.data_type != "e" and str(cell.value).strip().lower() != "none"
    }
    eligible_cols = {
        c
        for (r, c), cell in native.cells.items()
        if cell.data_type != "e" and str(cell.value).strip().lower() != "none"
    }
    for m in native.merges.values():
        if (m.min_row, m.min_col) in native.cells:
            eligible_rows.update(range(m.min_row, m.max_row + 1))
            eligible_cols.update(range(m.min_col, m.max_col + 1))
    rowmap, colmap = axis_map(eligible_rows), axis_map(eligible_cols)
    cases = []
    audit = []
    for m in sorted(native.merges.values(), key=lambda m: (m.min_row, m.min_col, m.max_row, m.max_col)):
        top, left, right = m.min_row, m.min_col, m.max_col
        if top != m.max_row or not 2 <= right - left + 1 <= 64 or (top, left) not in native.cells:
            continue
        for c in range(left + 1, right + 1):
            for r in range(top + 1, top + 9):
                if (r, c) not in native.cells:
                    continue
                candidates = [(hr, hc) for (hr, hc), (_, bottom) in existing.items() if hc == c and hr < r <= bottom]
                base = max(candidates, default=None)
                receipt = native.interpret(str(m), (r, c), entry["revision"])
                activated = bool(receipt)
                if receipt:
                    assert native.reopen(receipt, entry["revision"])
                    salt = f"statsheets-meaning-v1/{entry['uuid']}/{m}/{r}/{c}"
                    rank = digest(salt.encode())
                    audit.append((rank, (r, c, top, left, right, receipt)))
                cases.append([top, left, right, r, c, base[0] if base else None, activated])
    samples = []
    for rank, (r, c, top, left, right, receipt) in sorted(audit)[:1]:
        region = {}
        for i in set(range(max(top - 1, 1), min(r + 2, top + 13) + 1)):
            cols = sorted(
                set(chain(range(max(left - 2, 1), min(right + 3, left + 15)), range(max(c - 2, 1), c + 3), [1, 2]))
            )
            region[str(i)] = {
                ws.cell(i, j).coordinate: str(native.value(i, j))[:190] for j in cols if (i, j) in native.cells
            }
        samples.append(
            dict(
                id=rank[:16],
                rank=rank,
                source=entry["source"],
                original=str(TEMP / ("source-" + entry["uuid"] + ".xlsx")),
                revision=entry["revision"],
                url=entry["url"],
                sheet=ws.title,
                claim=receipt,
                context=region,
            )
        )
    w = Counter(cell.data_type for cell in native.cells.values())
    wb.close()
    return dict(
        id=entry["uuid"],
        opportunities=cases,
        samples=samples,
        rows=rowmap,
        columns=colmap,
        originalCells=len(native.cells),
        mergedRanges=len(native.merges),
        types=dict(w),
        errors=[],
    )


def run(panel):
    selection = json.loads((OUT / "selection.json").read_bytes())
    TEMP.mkdir(exist_ok=True)
    FORMS.mkdir(exist_ok=True)
    receipts = []
    started = time.monotonic()
    with zipfile.ZipFile(ARCHIVE) as z:
        prefix = z.namelist()[0] + "dataset/"
        for i, entry in enumerate(selection["panels"][panel]):
            native = z.read(prefix + entry["file_path"])
            assert digest(native) == entry["revision"]
            (TEMP / ("source-" + entry["uuid"] + ".xlsx")).write_bytes(native)
            try:
                result = read_row_record(entry, native)
            except (
                ValueError,
                TypeError,
                OverflowError,
                KeyError,
                IndexError,
                AttributeError,
                OSError,
                zipfile.BadZipFile,
            ) as e:
                result = dict(id=entry["uuid"], opportunities=[], samples=[], errors=[type(e).__name__ + ": " + str(e)])
            packed = gzip.compress(wire(result), mtime=0)
            (TEMP / ("prediction-" + entry["uuid"] + ".json.gz")).write_bytes(packed)
            receipts.append(
                dict(
                    id=entry["uuid"],
                    fileSHA=digest(packed),
                    opportunities=len(result["opportunities"]),
                    activations=sum(x[-1] for x in result["opportunities"]),
                    errors=result["errors"],
                )
            )
            if (i + 1) % 10 == 0:
                print(panel, i + 1, flush=True)
    (OUT / ("prediction-" + panel + ".json")).write_bytes(
        wire(
            dict(
                panel=panel,
                readerSHA=selection["policyLock"]["policy.py"],
                elapsedSeconds=time.monotonic() - started,
                receipts=receipts,
            )
        )
    )


def make_forms():
    panels = json.loads((OUT / "selection.json").read_bytes())["panels"]
    samples = []
    for p, rows in panels.items():
        assert (OUT / ("prediction-" + p + ".json")).exists()
        for row in rows:
            pth = TEMP / ("prediction-" + row["uuid"] + ".json.gz")
            raw = json.loads(gzip.decompress(pth.read_bytes()))
            samples.extend(raw["samples"])
    seen = set()
    chosen = []
    for s in sorted(samples, key=lambda s: s["rank"]):
        if s["source"] not in seen:
            chosen.append(s)
            seen.add(s["source"])
    rest = [s for s in sorted(samples, key=lambda s: s["rank"]) if s not in chosen]
    chosen = (chosen + rest)[:12]
    for n in [1, 2]:
        form = dict(
            rubric=(
                "Review whether the original merged parent qualifies this particular value via the "
                "stated child. Judge supported, incorrect, or uncertain against the original sheet. "
                "Verify file SHA256. The compact grid is a preview; use nearby native values and merged "
                "ranges if needed. Each card is from a distinct workbook. Do not consult publisher cell "
                "role labels or measure outcomes."
            ),
            cards=chosen[n - 1 :: 2],
        )
        (FORMS / f"blind-{n}.json").write_bytes(wire(form))
    print("review cards", len(chosen), "from", len(set(c["source"] for c in chosen)), "publishers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=["A", "B", "forms"])
    args = parser.parse_args()
    if args.panel == "forms":
        make_forms()
    else:
        run(args.panel)
