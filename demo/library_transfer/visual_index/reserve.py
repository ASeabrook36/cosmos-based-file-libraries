"""Prespecify post-retrieval model questions, independently of any new page ranking."""

from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import prepare as pdf

from .prepare import OUT


def run():
    rows = []
    key = lambda s: study.qc.digest(("library-pixels-native-reserve-v1/" + s).encode())
    for d in study.read(pdf.OUT / "selection.json")["files"]:
        old = set(d["native"])
        new = [q for q in d["questions"] if q not in old]
        q = min(new or d["questions"], key=key)
        qid = study.qc.digest((d["name"] + "\0" + q).encode())[:18]
        rows.append(
            dict(id=qid, collection="pdf", panel=d["panel"], question=q, file=d["name"], previousNative=q in old)
        )
    for panel in "AB":
        folder = study.RECORDS / "scans" / panel
        gs = study.read(folder / "gold.json")
        scopes = study.read(folder / "scope.json")
        old = {z["id"] for z in study.read(study.RECORDS / ("visual-" + panel.lower()) / "inputs.json")}
        fresh = sorted((q for q in gs if q["id"] not in old), key=lambda q: key(q["id"]))[:12]
        assert len(fresh) == 12
        rows.extend(
            dict(
                id=q["id"],
                collection="scan",
                panel=panel,
                question=q["question"],
                file=scopes[q["id"]],
                previousNative=False,
            )
            for q in fresh
        )
    assert len({r["id"] for r in rows}) == len(rows) == 52
    study.write_once(
        OUT / "native-reserve.json",
        dict(
            implementation=study.filehash(Path(__file__)),
            questionSelection="One question per original PDF, preferring previous visual-answer holdouts, "
            "and twelve new visual-answer questions per original scan panel. Some had preceding text-only runs.",
            confirmatoryReaders=["flat1900", "near1900", "ocrSelectedPageWith900", "visualSelectedPageWith900"],
            rows=rows,
        ),
    )
    print(Counter((r["collection"], r["panel"], r["previousNative"]) for r in rows))


if __name__ == "__main__":
    run()
