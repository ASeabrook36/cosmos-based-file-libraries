"""Freeze one deployment-style policy before reading the remaining native final answers."""
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.select import QUANTITY
from . import answers, planning, prepare

OUT = prepare.OUT / "selective-policy"


def freeze():
    questions = planning.inventory()
    order = list(dict.fromkeys(r[0] for r in answers.jobs(questions)))
    decisions = []
    for uid in order:
        q = questions[uid]
        original = planning.table(q)
        text = original.literal
        source = Source(text)
        one_card = Packet(source, q["document"], 0).card(0, len(text))
        charge = tokens(one_card)
        collection = bool(QUANTITY.search(q["question"]))
        for cap in (160, 900):
            decisions.append(dict(id=uid, panel=q["panel"], cohort=q["cohort"], cap=cap,
                                  holdout=uid not in order[:4], wholeTableTokens=charge,
                                  quantityExpression=collection,
                                  choice="full" if collection and charge > cap else "ordinary"))
    study.write_once(OUT / "routes.json", decisions)
    study.write_once(OUT / "lock.json", dict(
        code=study.filehash(Path(__file__)), routes=study.filehash(OUT / "routes.json"),
        historicalQuantityExpression=QUANTITY.pattern, selection=study.filehash(prepare.OUT / "selection-lock.json"),
        mainDesign=study.filehash(prepare.OUT / "answer-lock.json"),
        excludedDevelopment=order[:4], prospectiveCases=28,
        rule="Use the actual complete-table two-turn path only for a historical quantity-worded question when the exact cost of showing the entire table and its original source citation in one card exceeds the specified cap. Otherwise use the one-turn baseline. The card cost is observable at ingestion. The question trigger uses no table-specific terms, references, model calls or credentials.",
        primary="Report both source caps and both tiers for all 28 untouched answer outcomes. Compare against always ordinary, always full and identical triggers using visible only. Include source, charged model input/output, elapsed time, plan calls and source-paired intervals. Keep 4 earlier interim cases separately exploratory. This is a secondary policy replay prespecified after earlier source-only analysis and a four-table interim view, not independent validation of the original study."))


if __name__ == "__main__":
    freeze()
