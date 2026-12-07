"""Audit the source material that every retrieval policy actually exposed, before judging generated answers."""

import argparse
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare
from demo.library_transfer.natural_questions.outcomes import covers, merge

from . import search


def assess(texts, question, view):
    seen = defaultdict(list)
    for doc, a, b in view["ranges"]:
        seen[doc].append((a, b))
    visible = {doc: merge(spans, texts[doc]) for doc, spans in seen.items()}
    fact_coverage = []
    for fact in question["facts"]:
        options = [v for v in [fact["evidence"], *fact.get("alternatives", [])] if v]
        if not options:
            fact_coverage.append(None)
            continue
        good = False
        for group in options:
            found = []
            for s in group:
                doc, a, b = s["document"], s["start"], s["end"]
                assert texts[doc][a:b] == s["quote"] and a < b
                found.append(covers((a, b), visible.get(doc, [])))
            good |= all(found)
        fact_coverage.append(good)
    traceable = bool(fact_coverage) and all(x is not None for x in fact_coverage)
    return dict(
        hasPublishedProof=traceable,
        fullProof=all(fact_coverage) if traceable else None,
        sourcePresent=question["sourceDocument"] in seen,
        sourceTokens=view["tokens"],
    )


def run(scope):
    cases = []
    hashes = {}
    for panel in "AB":
        root = search.ROOT / panel
        folder = root / scope
        done = study.read(folder / "complete.json")
        hashes[panel] = study.filehash(folder / "complete.json")
        sources = outcomes.load(folder / "sources.json.gz")["texts"]
        assert study.filehash(folder / "sources.json.gz") == done["source"]
        keys = study.read(root / "eval/gold.json")
        for q in keys:
            qid = q["id"]
            stem = prepare.sha(qid)[:20]
            path = folder / (stem + ".json.gz")
            assert study.filehash(path) == done["questions"][qid]
            packet = outcomes.load(path)
            times = {
                f"{v['method']}/{v['cap']}": v["totalMs"] for v in outcomes.load(folder / (stem + ".time.json.gz"))
            }
            cases.append(
                dict(
                    id=qid,
                    panel=panel,
                    cohort=q["cohort"],
                    genre=q["genre"],
                    methods={
                        m: dict(**assess(sources, q, v), route=v["route"], ms=times[m])
                        for m, v in packet["views"].items()
                    },
                )
            )
    groups = defaultdict(list)
    for q in cases:
        for k in (
            "all",
            q["panel"],
            q["genre"],
            q["cohort"],
            ("without-link-enrichment" if q["cohort"] != "linked" else "enriched-links"),
        ):
            groups[k].append(q)
    summary = {}
    for g, qs in groups.items():
        metrics = {}
        for m in qs[0]["methods"]:
            vs = [q["methods"][m] for q in qs]
            cap = m.split("/")[1]
            diffs = {}
            for base in ("flat", "nearby"):
                both = [
                    (q["methods"][m]["fullProof"], q["methods"][base + "/" + cap]["fullProof"])
                    for q in qs
                    if q["methods"][m]["hasPublishedProof"]
                ]
                diffs[base] = dict(wins=sum(a and not b for a, b in both), losses=sum(b and not a for a, b in both))
            metrics[m] = dict(
                n=len(vs),
                traceable=sum(v["hasPublishedProof"] for v in vs),
                fullyCovered=sum(v["fullProof"] is True for v in vs),
                sourcePresent=sum(v["sourcePresent"] for v in vs),
                joins=sum(v["route"] == "linked then flat" for v in vs),
                meanTokens=mean(v["sourceTokens"] for v in vs),
                medianMs=median(v["ms"] for v in vs),
                vs=diffs,
            )
        summary[g] = metrics
    study.write_once(
        search.ROOT / (scope + "-evidence.json"),
        dict(
            scope=scope,
            sources=hashes,
            groups=summary,
            cases=cases,
            measure=(
                "All published spans for one valid proof per fact. 12 stories have no released span and one "
                "question has null annotations. Long original evidence ranges may contain more than is necessary "
                "to support an answer."
            ),
        ),
    )
    print(
        scope,
        {
            g: {m: (v["fullyCovered"], v["traceable"], v["joins"]) for m, v in metrics.items() if m.endswith("/900")}
            for g, metrics in summary.items()
            if g in ("all", "A", "B", "without-link-enrichment", "enriched-links")
        },
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scope", choices=("whole-library", "scoped"))
    run(cli.parse_args().scope)
