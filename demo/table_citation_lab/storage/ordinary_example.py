"""Reproduce the retained evidence for Sol's ordinary Subaru line citation using the recorded search."""

import argparse
import gzip
import json
import shutil
import tempfile
from pathlib import Path

from fli_demo.ordinary_line_archive import OrdinaryLineArchive
from fli_demo.table_answer_client import TableAnswerClient

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "records/table-citation-lab-20261206"
CORPUS = ROOT / "demo/table_citation_lab/autolink/fixture/mileage/originals"
LIBRARY = "mileage"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--output", type=Path, default=OUT / "storage/ordinary-line")
    opts = cli.parse_args()
    path = OUT / "line-transfer/sol/traces.json.gz"
    with gzip.open(path, "rt") as fh:
        row = next(r for r in json.load(fh) if r["id"] == "M04" and r["arm"] == "current")
    with tempfile.TemporaryDirectory(prefix="fli-ordinary-citation-") as tmp:
        db = Path(tmp) / "example.sqlite"
        with TableAnswerClient(CORPUS, LIBRARY) as reader:
            for search in row["searches"]:
                packet = reader.search(search["query"])
                assert len(packet["sources"]) == len(search["sources"])
                for live, old in zip(packet["sources"], search["sources"], strict=True):
                    assert all(live[k] == v for k, v in old.items())
            binding = reader.bind(row["answer"])
            (link,) = binding["links"]
            assert link["reference"] == "subaru.md:L9-L10"
            live_opening = reader.open(binding, 1)
            with OrdinaryLineArchive(db, LIBRARY) as store:
                receipt = store.save_lines(reader, binding)
        with OrdinaryLineArchive(db, LIBRARY) as fresh:
            opening = fresh.open_line(receipt["links"][0]["id"])
            assert {k: opening[k] for k in ("row", "header")} == live_opening
            assert fresh.last_reads == {"ordinaryLine": 1, "revision": 1, "header": 1, "row": 2}
            reads = dict(fresh.last_reads)
        result = {
            "trace": str(path.relative_to(ROOT)),
            "case": row["id"],
            "model": row["model"],
            "question": row["question"],
            "searchQueries": [p["query"] for p in row["searches"]],
            "retained": receipt,
            "opened": opening,
            "pointReads": reads,
        }
        for name, obj in [("binding.json", binding), ("example.json", result)]:
            raw = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
            if opts.verify:
                assert (opts.output / name).read_text() == raw
            else:
                opts.output.mkdir(exist_ok=True, parents=True)
                (opts.output / name).write_text(raw)
        if opts.verify:
            with OrdinaryLineArchive(opts.output / "example.sqlite", LIBRARY) as store:
                assert store.open_line(opening["id"]) == opening
            print("Verified the recorded Subaru answer, both source rows, exact header and retained database.")
        else:
            shutil.copyfile(db, opts.output / "example.sqlite")
            print(opening["id"])


if __name__ == "__main__":
    main()
