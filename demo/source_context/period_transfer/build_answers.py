"""Derive the citable fixed-packet answer rubric from the prespecified native cells."""

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from fli_demo.file_library_import import build

HERE = Path(__file__).resolve().parent
FILENAME = "attendance.xlsx.md"
DATE = {"C7": "March 1, 2024", "D7": "March 31, 2024", "N7": "April 1, 2024", "O7": "March 4, 2024"}
PERIOD = {
    "E7": "March 1, 2023 through March 1, 2024",
    "G7": "March 31, 2023 through March 31, 2024",
    "I7": "January 1, 2021 through March 1, 2024",
    "L7": "March 1, 2024 through April 1, 2024",
}
ABSENT = {"P09": "October 1, 2024", "P10": "February 29, 2024", "P12": "March 30, 2024"}


def save(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n")


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    q = json.loads((HERE / "questions.json").read_bytes())
    assert sha(HERE / "questions.json") == "f4aa674038dba28e8a92c0058b62f02e9184fc42aa3bf14ffc77013e587dce4e"
    assert sha(HERE / "attendance.xlsx") == "67a2ba0ed32788957d227d7c62420abd94e2f12bedd561770e5971d78feb2f5a"
    with tempfile.TemporaryDirectory() as f:
        raw = Path(f) / "raw"
        raw.mkdir()
        shutil.copyfile(HERE / "attendance.xlsx", raw / "attendance.xlsx")
        pub = Path(f) / "library"
        build(raw, pub)
        for dirname in ("corpus", "provenance"):
            shutil.copytree(pub / dirname, HERE / dirname, dirs_exist_ok=True)
    data = HERE / "corpus" / FILENAME
    lines = data.read_text().splitlines()
    book = load_workbook(HERE / "attendance.xlsx", read_only=False)
    sheet = book["Attendance"]
    assert sheet["A7"].value == "Coral Arcade"
    profile = json.loads((HERE / "provenance" / (FILENAME + ".grid.json")).read_bytes())
    questions = []
    gold = []
    for row in q:
        id_ = row["id"]
        questions.append({"id": id_, "question": row["question"]})
        claims = []
        for cell in row["required"]:
            v = sheet[cell].value
            col = sheet[cell].column_letter
            refs = profile["columnPaths"][col]
            hdr = [str(sheet[ref.split(":")[0]].value) for ref in refs]
            if cell in DATE:
                assert hdr == ["Tickets sold on date", DATE[cell]]
                fact = f"Coral Arcade sold {v} tickets on {DATE[cell]}."
            else:
                assert PERIOD[cell].replace("through", "to") in hdr[0] and hdr[-1] == "Tickets"
                fact = f"Coral Arcade's change from {PERIOD[cell]} was {v:+d} tickets."
            claims.append(
                {
                    "id": f"{id_}C{len(claims) + 1}",
                    "fact": fact,
                    "evidence": [{"file": FILENAME, "start": n, "end": n, "quote": lines[n - 1]} for n in (3, 4, 7)],
                }
            )
        if not claims:
            date = ABSENT[id_]
            assert all(date != str(sheet.cell(4, c).value) for c in range(2, 16))
            claims = [
                {
                    "id": f"{id_}C1",
                    "fact": (
                        f"Coral Arcade has no observation for {date} in this published workbook, "
                        "so the requested ticket amount cannot be established."
                    ),
                    "abstention": True,
                    "evidence": [],
                }
            ]
        gold.append(
            {
                **questions[-1],
                "category": "missing date"
                if not row["required"]
                else "attendance"
                if row["required"][0] in DATE
                else "period change",
                "unanswerable": not row["required"],
                "claims": claims,
            }
        )
    book.close()
    dest = HERE / "evaluation"
    dest.mkdir(exist_ok=True)
    save(dest / "questions.json", questions)
    save(dest / "gold.json", gold)
    save(
        dest / "manifest.json",
        {
            "study": "Theatre date hint fixed-packet answer transfer",
            "documents": {FILENAME: sha(data)},
            "questionsSHA256": sha(dest / "questions.json"),
            "goldSHA256": sha(dest / "gold.json"),
            "originalSHA256": sha(HERE / "attendance.xlsx"),
            "authoringManifestSHA256": sha(HERE / "questions.json"),
        },
    )


if __name__ == "__main__":
    main()
