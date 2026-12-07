"""Score the calculations issued against actual top-ranked tables, distinguishing source errors from arithmetic."""

from statistics import mean

from demo.library_transfer.claim_evidence import search as storage
from demo.library_transfer.eval import study
from demo.library_transfer.verified_table_ops import operation
from demo.library_transfer.verified_table_ops.score import equivalent, numeric_gold

from . import search

READERS = ("flat190", "flat425", "flatAndSchema", "schema", "fieldBlind", "linkedFields", "displaced")


def run():
    assert all((search.OUT / p / "compute-complete.json").exists() for p in "AB")
    data = []
    for panel in "AB":
        dest, base = search.OUT / panel, search.POOL / panel
        queries = {q["id"]: q for q in study.read(base / "questions.json")}
        gold = {q["id"]: q["answer"] for q in study.read(base / "eval/answers.json")}
        ranks = study.read(dest / "ranks.json")["rows"]
        manifest = study.read(dest / "compute-complete.json")
        assert manifest["inputs"] == study.filehash(dest / "compute-lock.json")
        for r in ranks:
            qid = r["id"]
            question = queries[qid]
            expected = gold[qid]
            f = dest / "compute" / (qid + ".json.gz")
            assert manifest["packets"][qid] == study.filehash(f)
            responses = storage.load(f)["results"]
            row = dict(id=qid, panel=panel, cohort=question["cohort"], numeric=numeric_gold(expected), methods={})
            for method in READERS:
                doc = r["orders"][method][0]
                x = responses[doc]
                full = x["full"]
                if full["certificate"]:
                    assert full["receiptSHA256"] == operation.digest(full["receipt"])
                on_target = doc == question["document"]
                correct = bool(equivalent(full["answer"], expected))
                ordinary = {}
                for a, v in x["ordinary"].items():
                    match = bool(equivalent(v["answer"], expected))
                    ordinary[a] = dict(
                        exact=match,
                        grounded=match and on_target,
                        complete=match and on_target and v["certificate"],
                        tokens=v["tokens"],
                    )
                row["methods"][method] = dict(
                    top1=on_target,
                    correct=correct,
                    grounded=correct and on_target,
                    complete=correct and on_target and full["certificate"],
                    coincidental=correct and not on_target,
                    issued=bool(full["certificate"]),
                    wire=x["returnedTokens"],
                    ordinary=ordinary,
                )
            data.append(row)
    assert len(data) == 144
    groups = {}
    for panel in ("both", "A", "B"):
        for name in ("all", "natural", "quantity_wording", "quantity_numeric"):
            subs = [
                r
                for r in data
                if (panel == "both" or r["panel"] == panel)
                and (
                    name == "all"
                    or r["cohort"] == name
                    or name == "quantity_numeric"
                    and r["cohort"] == "quantity_wording"
                    and r["numeric"]
                )
            ]
            totals = {}
            for method in READERS:
                ss = [r["methods"][method] for r in subs]
                totals[method] = dict(
                    n=len(ss),
                    **{
                        k: sum(v[k] for v in ss)
                        for k in ("top1", "correct", "grounded", "complete", "coincidental", "issued")
                    },
                    meanWire=mean(v["wire"] for v in ss),
                    ordinary={
                        a: dict(
                            **{k: sum(v["ordinary"][a][k] for v in ss) for k in ("exact", "grounded", "complete")},
                            meanTokens=mean(v["ordinary"][a]["tokens"] for v in ss),
                        )
                        for a in ss[0]["ordinary"]
                    },
                )
            groups[panel + "/" + name] = totals
    study.write_once(
        search.OUT / "answer-scores.json",
        dict(
            groups=groups,
            denotationImplementation=study.filehash(study.TRIAL / "verified_table_ops/score.py"),
            interpretations="Grounded requires original target table plus published denotation. Complete also requires "
            "every inspected input "
            "needed by that expression. Neither score proves that the expression interprets the question correctly.",
        ),
    )
    for name, methods in groups.items():
        if name.startswith("both/"):
            print(
                name,
                [
                    (
                        m,
                        methods[m]["n"],
                        methods[m]["top1"],
                        methods[m]["complete"],
                        max(v["grounded"] for v in methods[m]["ordinary"].values()),
                        methods[m]["coincidental"],
                    )
                    for m in ("flat190", "linkedFields")
                ],
            )


if __name__ == "__main__":
    run()
