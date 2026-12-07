"""Replay strong conventional windows at the actual evidence allowance used by the verified menu."""

from contextlib import ExitStack, closing
from statistics import mean
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Source
from demo.library_transfer.hierarchy_navigation.ranges import Originals
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from . import fixtures, opportunity, passages, prepare


def run():
    out = prepare.OUT
    assert (out / "realized-budget-diagnostic-plan.json").exists()
    _, readers = study.verify_seal(out)
    raw = {r["id"]: r for r in study.read(study.root_for("capability-menu-passages") / "packets.json")}
    full = {r["id"]: r for r in study.read(out / "published-source-opportunity.json")["rows"]}
    answers = {(r["id"], r["tier"]): r for r in study.read(out / "answers.json") if r["arm"] == "verified"}
    corpus = fixtures.OUT / "corpus"
    inventory = study.read(fixtures.OUT / "selection.json")["sources"]
    original = Originals(corpus, {n: v["sha256"] for n, v in inventory.items()})
    sources = {n: Source(n, (corpus / n).read_text()) for n in inventory}
    by_doc = {n: s.windows(s.root, 125) for n, s in sources.items()}
    scopes = {**by_doc, None: [w for group in by_doc.values() for w in group]}
    rows = []
    with ExitStack() as stack:
        encoder = stack.enter_context(DenseEncoder("/private/tmp/fli-capabilities-originals.sqlite"))
        indexes = {}
        for k, seq in scopes.items():
            texts = [inventory[w.doc]["title"] + "\n" + sources[w.doc].text[w.lo : w.hi] for w in seq]
            ix = Hybrid(texts, encoder)
            stack.enter_context(closing(ix.db))
            indexes[k] = ix
        for i, q in readers.items():
            doc = q["document"]
            active = doc if q["scope"] == "active-file" else None
            v = encoder.encode([q["question"]], cache=False)[0]
            score = indexes[active].scores(q["question"], v)
            order = np.argsort(-score, kind="stable")
            expected = passages.views(scopes[active], order, score, sources, original)
            assert all(raw[i][k] == x for k, x in expected.items())
            body = opportunity.Body(corpus / doc)
            proof = full[i]["proofLines"]

            def covered(items, origin=body, spans=proof, name=doc):
                if not spans:
                    return None
                ranges = [origin.bounds(s) for s in items if s["document"] == name]
                return any(all(origin.full(ranges, start) for start in side) for side in spans)

            for t in study.native.MODELS:
                a = answers[i, t]
                evidence = list(q["verified"]["sources"])
                budget = q["verified"]["tokens"]
                for f in a["followups"]:
                    budget += f["packet"]["tokens"]
                    evidence.extend(f["packet"]["sources"])
                with patch.object(passages, "TOTAL", budget):
                    fixed = passages.views(scopes[active], order, score, sources, original)
                rows.append(
                    {
                        "id": i,
                        "tier": t,
                        "genre": q["genre"],
                        "verified": {"tokens": budget, "complete": covered(evidence)},
                        **{k: {"tokens": x["tokens"], "complete": covered(x["sources"])} for k, x in fixed.items()},
                    }
                )
    summary = {}
    for t in study.native.MODELS:
        for kind in ("verified", "flat", "nearby"):
            g = [r[kind] for r in rows if r["tier"] == t]
            summary[t + "/" + kind] = {
                "n": len(g),
                "keyed": sum(z["complete"] is not None for z in g),
                "complete": sum(bool(z["complete"]) for z in g),
                "meanTokens": round(mean(z["tokens"] for z in g), 1),
            }
    result = {
        "verifiedAnswers": study.filehash(out / "answers.json"),
        "sourceFreeze": study.filehash(out / "serving-freeze.json"),
        "plan": study.filehash(out / "realized-budget-diagnostic-plan.json"),
        "summary": summary,
        "rows": rows,
    }
    study.write_once(out / "realized-budget-source-coverage.json", result)
    print(summary, flush=True)


if __name__ == "__main__":
    run()
