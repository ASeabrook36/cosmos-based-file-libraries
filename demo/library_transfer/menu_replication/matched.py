"""Compare actual interactive source reads with ordinary views packed into the same per-query allowance."""

import argparse
from contextlib import closing
from statistics import mean
from unittest.mock import patch

import numpy as np

from demo.library_transfer.capability_panel import passages
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.hierarchy.reader import Source
from demo.library_transfer.hierarchy_navigation.ranges import Originals
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from . import bank, opportunity, select


def originals():
    corpus = select.OUT / "corpus"
    inv = study.read(select.OUT / "selection.json")["sources"]
    sources = {k: Source(k, (corpus / k).read_bytes().decode()) for k in inv}
    verifier = Originals(corpus, {k: v["sha256"] for k, v in inv.items()})
    return inv, sources, verifier


def freeze():
    out = bank.MAIN
    if (out / "realized-budget-plan.json").exists():
        return
    assert not (out / "answers.json").exists()
    _, questions = study.verify_seal(out)
    _, ordinary = study.verify_seal(bank.ORDINARY)
    inventory, docs, verifier = originals()
    indexed = {}
    with DenseEncoder("/private/tmp/fli-capabilities-originals.sqlite") as encoder:
        for uid, q in questions.items():
            doc = q["document"]
            src = docs[doc]
            windows = src.windows(src.root, 125)
            index = Hybrid([inventory[doc]["title"] + "\n" + src.text[w.lo : w.hi] for w in windows], encoder)
            with closing(index.db):
                vec = encoder.encode([q["question"]], cache=False)[0]
                scores = index.scores(q["question"], vec)
                ranking = np.argsort(-scores, kind="stable")
                views = passages.views(windows, ranking, scores, docs, verifier)
            assert all(v == ordinary[uid][a] for a, v in views.items())
            indexed[uid] = dict(
                doc=doc, scores=scores.tolist(), ranking=ranking.tolist(), windows=[[w.lo, w.hi] for w in windows]
            )
    study.write_once(out / "realized-budget-ranks.json", indexed)
    study.write_once(
        out / "realized-budget-plan.json",
        dict(
            sourceFreeze=study.filehash(out / "source-gate.json"),
            rankFreeze=study.filehash(out / "realized-budget-ranks.json"),
            allRows=len(indexed),
            measures=["at least one complete original human-marked span", "all complete original marked spans"],
            rule="For each model and each interactive arm, replay its actual opening and successful source reads. "
            "Apply its realized evidence-token total as the flat and nearby per-query allowance. Preserve "
            "identical original dense/lexical ranks. Verify all 80 controls against their original fully "
            "capped packets before accepting any equal-budget comparisons. This is source-only, not a "
            "prediction of how the models would answer at the lower allowance.",
        ),
    )
    print("Confirmed source parity for", len(indexed) * 2, "ordinary packets", flush=True)


def measure():
    root = bank.MAIN
    freeze()
    plan = study.read(root / "realized-budget-plan.json")
    assert plan["rankFreeze"] == study.filehash(root / "realized-budget-ranks.json")
    scores = study.read(root / "realized-budget-ranks.json")
    refs = {x["id"]: x for x in study.read(select.OUT / "original-reference.json")}
    _, qs = study.verify_seal(root)
    inv, docs, verifier = originals()
    rows = []
    for a in study.read(root / "answers.json"):
        uid = a["id"]
        r = scores[uid]
        doc = r["doc"]
        src = docs[doc]
        q = qs[uid]
        body = src.text
        starts = opportunity.line_starts(body)
        w = opportunity.annotations(refs[uid], body, starts)
        windows = src.windows(src.root, 125)
        assert [[v.lo, v.hi] for v in windows] == r["windows"]
        opening = q[a["arm"]]
        views = [opening, *[s["packet"] for s in a["followups"]]]
        budget = sum(v["tokens"] for v in views)
        with patch.object(passages, "TOTAL", budget):
            rebudgeted = passages.views(windows, r["ranking"], r["scores"], docs, verifier)
        items = {
            "actual": (budget, [s for v in views for s in v["sources"]]),
            **{arm: (v["tokens"], v["sources"]) for arm, v in rebudgeted.items()},
        }
        row = dict(id=uid, tier=a["tier"], menu=a["arm"], family=q["genre"], keyed=bool(w) and all(w), views={})
        for typ, (used, spans) in items.items():
            intervals = opportunity.source_ranges({"sources": spans}, doc, inv[doc]["sha256"], body, starts)
            visible = opportunity.is_visible(w, intervals, body)
            row["views"][typ] = dict(tokens=used, any=bool(visible), all=bool(w) and len(visible) == len(w))
        rows.append(row)
    output = {}
    for menu in ("static", "verified"):
        for tier in ("luna", "sol"):
            selection = [q for q in rows if q["menu"] == menu and q["tier"] == tier]
            for typ in ("actual", "flat", "nearby"):
                keyed = [q["views"][typ] for q in selection if q["keyed"]]
                output[menu + "/" + tier + "/" + typ] = dict(
                    n=len(selection),
                    keyed=len(keyed),
                    any=sum(s["any"] for s in keyed),
                    all=sum(s["all"] for s in keyed),
                    meanEvidenceTokens=round(mean(q["views"][typ]["tokens"] for q in selection), 1),
                )
    study.write_once(
        root / "realized-budget-source.json",
        dict(
            plan=study.filehash(root / "realized-budget-plan.json"),
            native=study.filehash(root / "answers.json"),
            summary=output,
            rows=rows,
        ),
    )
    shown = [[k, v["keyed"], v["any"], v["all"], v["meanEvidenceTokens"]] for k, v in output.items()]
    (root / "realized-budget-source.md").write_text(
        "\n\n".join(
            [
                "# Source reach at the amount each model actually chose to read",
                plan["rule"],
                table(
                    [
                        "Menu / model / source delivery",
                        "Questions with marked spans",
                        "Any marked",
                        "All marked",
                        "Mean source tokens across all 40",
                    ],
                    shown,
                ),
                "The scorer accepts alternative occurrences of a marked phrase. It reports any and all marks because "
                "the release labels relevance. The primary model study retains all 40 cases.",
            ]
        )
        + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "measure"))
    a = cli.parse_args()
    freeze() if a.action == "freeze" else measure()
