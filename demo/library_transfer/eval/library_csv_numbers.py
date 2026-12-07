"""Apply the preexisting identical financial calculator to each visible source-cell set from actual CSV ingestion."""

import csv
from collections import defaultdict

from demo.library_transfer.eval import library_csv_finance as csv_trial
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder


def main():
    import typed_percent_confirmation as percent

    out = csv_trial.OUT
    lock = study.read(out / "freeze.json")
    assert study.filehash(out / "views.json") == lock["viewsSHA256"]
    coordinates = {}
    for p in (
        study.root_for("numeric-table-opportunity") / "source-opportunity.json",
        study.root_for("typed-table-percent") / "coordinate-oracle.json",
    ):
        coordinates.update({r["id"]: r for r in study.read(p)["questions"]})
    source_score = {(r["id"], r["arm"], r["cap"]): r["withLabels"] for r in study.read(out / "results.json")["rows"]}
    groups = defaultdict(list)
    for v in study.read(out / "views.json"):
        groups[v["document"]].append(v)
    rows = []
    by = defaultdict(list)
    with DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc:
        for doc, vs in groups.items():
            with (out / "corpus" / doc).open(newline="") as f:
                table = csv_trial.Table(list(csv.reader(f)), doc, enc)
            try:
                for v in vs:
                    oracle = coordinates[v["id"]]
                    visible = {tuple(k) for k in v["visibleSourceCells"]}
                    resolve = percent.solve if v["genre"].endswith("percent") else csv_trial.Table.solve
                    answer = resolve(table, oracle["question"], visible)
                    good = False
                    if answer:
                        used = {tuple(k) for k in answer["cells"]}
                        assert used <= visible
                        good = (
                            csv_trial.original.amount(answer["value"])
                            == csv_trial.original.amount(oracle["officialAnswer"])
                            and used == {tuple(k) for k in oracle["zeroBasedSourceCells"]}
                            and source_score[v["id"], v["arm"], v["cap"]]
                        )
                    record = dict(
                        id=v["id"],
                        document=doc,
                        genre=v["genre"],
                        arm=v["arm"],
                        cap=v["cap"],
                        answer=answer,
                        groundedNumeric=good,
                    )
                    rows.append(record)
                    by[v["cap"], v["arm"]].append(record)
            finally:
                table.close()
    mean = [
        dict(
            cap=c,
            arm=a,
            n=len(rs),
            groundedNumeric=sum(r["groundedNumeric"] for r in rs),
            byFamily={s: sum(r["groundedNumeric"] for r in rs if r["genre"] == s) for s in csv_trial.STAGES},
        )
        for (c, a), rs in sorted(by.items())
    ]
    study.write_once(
        out / "calculator.json", dict(freezeSHA256=study.filehash(out / "freeze.json"), summaries=mean, rows=rows)
    )
    print([(r["cap"], r["arm"], r["groundedNumeric"]) for r in mean])


if __name__ == "__main__":
    main()
