"""Replay a diagnostic against a named, independently verified workbook after freezing both search policies."""

import json

import openpyxl

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import load

from .freeze import verify
from .index import CACHE, OUT


def replay():
    verify()
    panel = "product_manager"
    dest = OUT / panel
    source = "task_386/NPS_survey_data_2026-02.xlsx"
    sheet = "Kai Fang Ti_NLPBiao Zhu"
    qid = "ws_lite_386_aq002"
    record = next(x for x in study.read(dest / "intake/complete.json")["files"] if x["path"] == source)
    frozen = load(dest / "intake" / record["filename"])
    fields = {a["id"]: a for a in frozen["atoms"] if a["location"].get("sheet") == sheet}
    by_label = {}
    for title in ("Sentiment Polarity", "Sentiment Score"):
        (h,) = [a for a in fields.values() if a["kind"] == "table_header" and a["text"] == title]
        by_label[title] = (h, [a for a in fields.values() if a["kind"] == "cell" and h["id"] in a["context"]])
    loc = CACHE / "input" / panel / source
    assert study.filehash(loc) == frozen["revision"]
    book = openpyxl.load_workbook(loc, read_only=True, data_only=True)
    try:
        original = book[sheet]
        verified = {}
        for title, (header, members) in by_label.items():
            column = header["location"]["column"]
            rows = [(a["location"]["row"], a["location"]["cell"], a["text"]) for a in members]
            assert original[header["location"]["cell"]].value == title
            originals = [
                (c.row, c.coordinate, str(c.value))
                for (c,) in original.iter_rows(min_col=column, max_col=column, min_row=header["location"]["row"] + 1)
                if c.value is not None
            ]
            assert rows == originals
            verified[title] = dict(
                header=header["location"]["cell"],
                rows=len(rows),
                count=sum(v == "Negative" for _, _, v in rows),
                first=rows[0][1],
                last=rows[-1][1],
            )
    finally:
        book.close()
    published = next(q for q in json.loads((CACHE / "evaluator" / panel / "gold.json").read_bytes()) if q["id"] == qid)
    result = dict(
        id=qid,
        question=published["question"],
        source=source,
        revision=frozen["revision"],
        sheet=sheet,
        publishedAnswer=published["gold_answer"],
        program=published["gold_evidence"][0]["query"],
        fields=verified,
        scope="Annotated response sheet; exact source replay with the worksheet and filter specified after release.",
    )
    study.write_once(OUT / "evaluator/table-source/survey-replay.json", result)
    print(result["fields"])


if __name__ == "__main__":
    replay()
