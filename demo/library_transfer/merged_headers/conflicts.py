"""Inspect fixed simple typed labels against their own consecutive native data, without annotations."""

import json
from collections import Counter

import openpyxl

from demo.library_transfer.workspace_build.intake import wire

from .policy import NativeSheet, typed_compatible
from .predict import TEMP
from .selection import OUT


def run():
    sel = json.loads((OUT / "selection.json").read_bytes())
    cases = []
    errors = []
    for panel, rows in sel["panels"].items():
        for row in rows:
            file = TEMP / ("source-" + row["uuid"] + ".xlsx")
            try:
                wb = openpyxl.load_workbook(file, keep_links=False, data_only=True)
                sh = NativeSheet(wb[row["sheet_name"]])
            except (ValueError, TypeError, OverflowError, KeyError, IndexError, AttributeError, OSError) as ex:
                errors.append(dict(id=row["uuid"], reason=type(ex).__name__))
                continue
            for (r, c), anchor in sh.cells.items():
                if str(anchor.value).strip().casefold() not in {"year", "month", "quarter"}:
                    continue
                samples = []
                for k in range(r + 1, r + 9):
                    if (k, c) not in sh.cells:
                        break
                    samples.append(sh.cells[k, c])
                answer = typed_compatible(anchor.value, [s.value for s in samples])
                cases.append(
                    dict(
                        panel=panel,
                        sheetId=row["uuid"],
                        source=row["source"],
                        file=row["file_path"],
                        sheet=row["sheet_name"],
                        cell=anchor.coordinate,
                        field=str(anchor.value),
                        sample=[dict(cell=q.coordinate, text=str(q.value)) for q in samples],
                        decision="consistent" if answer is True else "conflict" if answer is False else "abstain",
                    )
                )
            wb.close()
    (OUT / "typed-fields.json").write_bytes(
        wire(dict(cases=cases, errors=errors, counts=dict(Counter(c["decision"] for c in cases))))
    )
    print(len(cases), Counter(c["decision"] for c in cases), len(errors))


if __name__ == "__main__":
    run()
