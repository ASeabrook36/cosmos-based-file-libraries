"""Run the original seven table locators unchanged across every original public test table."""
import csv
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.table_discovery import search as frozen
from demo.library_transfer.verified_table_ops import select
from . import planning, prepare

OUT = prepare.OUT / "complete-library"
INPUT = OUT / "input"
OUTPUT = OUT / "rankings"
PANEL = "421"


def stage():
    base = INPUT / PANEL
    source = base / "tables"
    source.mkdir(parents=True, exist_ok=True)
    docs = []
    with zipfile.ZipFile(select.ZIP) as archive:
        with archive.open(select.PREFIX + "data/pristine-unseen-tables.tsv") as raw:
            contexts = {r["context"] for r in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"), delimiter="\t")}
        for name in sorted(contexts):
            uid = prepare.order("source", name)[:16]
            meta = json.loads(archive.read(select.PREFIX + name.replace("csv", "page").replace(".page", ".json")))
            raw = archive.read(select.PREFIX + name.removesuffix("csv") + "tsv")
            sha = select.history.select.digest(raw)
            path = source / (uid + ".tsv")
            if not path.exists():
                path.write_bytes(raw)
            assert study.filehash(path) == sha
            docs.append(dict(document=uid, title=meta["title"], context=name, source={"tsv":{"sha256":sha}}))
    ids = {r["document"] for r in docs}
    all_q = planning.inventory()
    assert len(ids) == len(docs) == 421 and len(all_q) == 32
    assert all(r["document"] in ids for r in all_q.values())
    for panel in "AB":
        for item in study.read(prepare.OUT / panel / "documents.json"):
            assert study.filehash(source / (item["document"] + ".tsv")) == item["sha256"]["tsv"]
    neutral = [dict(id=r["id"], question=r["question"]) for r in all_q.values()]
    study.write_once(base/"documents.json", docs)
    study.write_once(base/"questions.json", neutral)
    fields = dict(articles=len(docs), release=select.COMMIT,
                  corpus=study.filehash(base/"documents.json"), neutral=study.filehash(base/"questions.json"),
                  original32=study.filehash(prepare.OUT/"selection-lock.json"),
                  frozenRouter=study.filehash(Path(frozen.__file__)), sourceBuilder=study.filehash(Path(__file__)),
                  primaryRouter="flat190", allFrozenAlternatives=True,
                  protocol="Search all 421 original test tables with the same seven frozen algorithms. Pass only original question/id into search. The native questions were originally about a supplied table. Compare the fixed rankings to the source IDs after the ranking artifact is sealed. First hit is primary; first three and five describe discovery opportunity only. For each answer path report separately the observed joint rate of retrieving the intended first table and producing a supported or exact original answer when scoped to it. Native answers on wrong documents are unobserved. Keep all 32 including scope-heavy wording; do not supply a source or title in the query. No new model sessions.")
    study.write_once(INPUT/"selection-lock.json", fields)


if __name__ == "__main__":
    stage()
    with patch.multiple(frozen, POOL=INPUT, OUT=OUTPUT):
        frozen.run(PANEL)
