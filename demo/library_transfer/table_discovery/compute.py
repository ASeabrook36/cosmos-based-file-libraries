"""Run identical source-only calculations on the actual table each discovery method selected."""

import argparse
from pathlib import Path
from time import perf_counter

from demo.library_transfer.claim_evidence import search as storage
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import operation, packets, plan
from demo.library_transfer.verified_table_ops.run import compact, lightweight

from . import search


def run(panel):
    out, src = search.OUT / panel, search.POOL / panel
    rankings = study.read(out / "ranks.json")
    assert rankings["code"] == study.filehash(out / "reader-lock.json")
    lock = study.read(search.POOL / "reader-lock.json")
    assert all(study.filehash(study.ROOT / k) == sha for k, sha in lock["files"].items())
    study.write_once(
        out / "compute-lock.json",
        dict(
            code=study.filehash(Path(__file__)),
            calculator=study.filehash(search.POOL / "reader-lock.json"),
            ranks=study.filehash(out / "ranks.json"),
        ),
    )
    docs = {d["document"]: d for d in study.read(src / "documents.json")}
    questions = {q["id"]: q["question"] for q in study.read(out / "questions.json")}
    actual = {k: operation.Table.read(src / "tables" / (k + ".tsv")) for k in docs}
    assert all(actual[k].sha == v["source"]["tsv"]["sha256"] for k, v in docs.items())
    planners = {d: plan.Planner(t) for d, t in actual.items()}
    hashes = {}
    with DenseEncoder(search.TEMP / f"table-discovery-compute-{panel}.sqlite") as enc:
        for ranking in rankings["rows"]:
            uid = ranking["id"]
            dest = out / "compute" / (uid + ".json.gz")
            if not dest.exists():
                results = {}
                for doc in sorted({r[0] for r in ranking["orders"].values()}):
                    tab = actual[doc]
                    t0 = perf_counter()
                    expression = planners[doc].plan(questions[uid])
                    result = operation.execute(tab, expression)
                    ms = 1000 * (perf_counter() - t0)
                    rendered = compact(doc, result)
                    if result["certificate"]:
                        assert result["receiptSHA256"] == operation.digest(result["receipt"])
                    ordinary = {}
                    for arm, (visible, view) in packets.ordinary(
                        tab, docs[doc]["title"], questions[uid], doc, enc
                    ).items():
                        if arm.endswith("/900") and "/whole/" not in arm:
                            v = operation.execute(tab, expression, visible)
                            ordinary[arm] = dict(
                                **lightweight(v),
                                tokens=view["tokens"],
                                textSHA256=view["textSHA256"],
                                spans=view["spans"],
                            )
                    results[doc] = dict(
                        source=tab.sha,
                        expression=expression,
                        full=result,
                        rendered=rendered,
                        returnedTokens=tokens(rendered),
                        planPlusComputeMs=ms,
                        ordinary=ordinary,
                    )
                storage.store(dest, dict(id=uid, results=results))
            hashes[uid] = study.filehash(dest)
    study.write_once(
        out / "compute-complete.json", dict(inputs=study.filehash(out / "compute-lock.json"), packets=hashes)
    )
    print(panel, len(hashes), "unscoped answers sealed", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    run(cli.parse_args().panel)
