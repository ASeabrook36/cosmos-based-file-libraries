"""Reopen revision-bound merged-header citations from native workbook bytes after a restart."""

import gzip
import io
import json
from pathlib import Path

import openpyxl
from openpyxl.utils.cell import get_column_letter

from demo.library_transfer.workspace_build.intake import digest, wire

from .policy import NativeSheet
from .predict import TEMP
from .selection import OUT


def reopen_original(filename, receipt):
    data = Path(filename).read_bytes()
    if digest(data) != receipt.get("revision"):
        return False
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
    try:
        if receipt.get("sheet") not in wb.sheetnames:
            return False
        return NativeSheet(wb[receipt["sheet"]]).reopen(receipt, receipt["revision"])
    finally:
        wb.close()


def run():
    rows = []
    for panel, files in json.loads((OUT / "selection.json").read_bytes())["panels"].items():
        for row in files:
            uid = row["uuid"]
            source = TEMP / ("source-" + uid + ".xlsx")
            raw = json.loads(gzip.decompress((TEMP / ("prediction-" + uid + ".json.gz")).read_bytes()))
            issued = [x for x in raw["opportunities"] if x[-1]]
            if not issued:
                continue
            data = source.read_bytes()
            assert digest(data) == row["revision"]
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
            sh = wb[row["sheet_name"]]
            candidate = NativeSheet(sh)
            merges = {str(rg) for rg in sh.merged_cells.ranges}
            receipts = []
            for top, left, right, r, c, _, _ in issued:
                span = f"{get_column_letter(left)}{top}:{get_column_letter(right)}{top}"
                assert span in merges
                parent = sh.cell(top, left)
                child = sh.cell(top + 1, c)
                target = sh.cell(r, c)
                expected = dict(
                    revision=row["revision"],
                    sheet=sh.title,
                    merge=span,
                    anchor=parent.coordinate,
                    header=str(parent.value),
                    child=child.coordinate,
                    childText=str(child.value),
                    cell=target.coordinate,
                    value=str(target.value),
                )
                assert candidate.reopen(expected, row["revision"])
                receipts.append(expected)
            wb.close()
            assert reopen_original(source, receipts[0])
            assert not reopen_original(source, dict(receipts[0], revision="old"))
            assert not reopen_original(source, dict(receipts[0], header="tampered original"))
            stored = gzip.compress(wire(receipts), mtime=0)
            (OUT / "receipts").mkdir(exist_ok=True)
            (OUT / "receipts" / (uid + ".json.gz")).write_bytes(stored)
            rows.append(
                dict(panel=panel, id=uid, revision=row["revision"], receipts=len(receipts), sha256=digest(stored))
            )
    (OUT / "receipt-replay.json").write_bytes(wire(dict(files=rows, total=sum(x["receipts"] for x in rows))))
    print(len(rows), sum(x["receipts"] for x in rows))


if __name__ == "__main__":
    run()
