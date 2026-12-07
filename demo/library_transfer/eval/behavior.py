"""Count real optional tool use and whether it added the full known source witness for each graded episode."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

import study

from demo.library_transfer.analysis import packet_result


def behavior(out):
    d, packets = study.verify_seal(out)
    reviews = study.read(out / "reviews.json")["rows"]
    reviews = {(z["id"], z["tier"], z["arm"]): z for z in reviews}
    answers = study.read(out / "answers.json")
    fixture = study.ROOT / d["fixture"]
    corpus = fixture / "corpus"
    originals = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*") if p.is_file()}
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    results = defaultdict(list)
    for a in answers:
        qid, tier, arm = a["id"], a["tier"], a["arm"]
        opening = packets[qid][arm]
        ops = a["followups"]
        deliveries = [opening, *[o["packet"] for o in ops]]
        q = gold[qid]
        before = packet_result(q, opening, originals).get("wholeWitnessesExposed")
        if before is None:
            after = None
        else:
            after = packet_result(q, {"sources": [s for v in deliveries for s in v["sources"]]}, originals)[
                "wholeWitnessesExposed"
            ]
        results[arm].append(
            dict(
                id=qid,
                tier=tier,
                genre=q["genre"],
                supported=reviews[qid, tier, arm]["supported"],
                initialWitness=before,
                finalWitness=after,
                followupCount=len(ops),
                attempted=a["attemptedCalls"],
                operations=[o["tool"] for o in ops],
                documentSearches=sum(
                    o["tool"] == "search_passages"
                    and bool(o["args"].get("document") or o["packet"].get("resolvedDocument"))
                    for o in ops
                ),
                visibleSourceTokens=sum(v["tokens"] for v in deliveries),
                tokenTotals=a["usage"],
                elapsedMs=a["elapsedMs"],
            )
        )
    metrics = {}
    for arm, rs in results.items():
        labeled = [z for z in rs if z["initialWitness"] is not None]
        rescued = [z for z in labeled if not z["initialWitness"] and z["finalWitness"]]
        metrics[arm] = dict(
            n=len(rs),
            stoppedAfterOpening=sum(z["followupCount"] == 0 for z in rs),
            oneFollowup=sum(z["followupCount"] == 1 for z in rs),
            twoFollowups=sum(z["followupCount"] == 2 for z in rs),
            toolTypes=dict(Counter(op for z in rs for op in z["operations"])),
            attemptedCalls=sum(z["attempted"] for z in rs),
            scopedSearches=sum(z["documentSearches"] for z in rs),
            exactGoldEligible=len(labeled),
            hadCompleteOfficialWitnessBefore=sum(z["initialWitness"] for z in labeled),
            hadCompleteOfficialWitnessAfter=sum(z["finalWitness"] for z in labeled),
            gainedCompleteWitness=len(rescued),
            supportedWhenWitnessGained=sum(z["supported"] for z in rescued),
            supported=sum(z["supported"] for z in rs),
            sourceTokensMean=mean(z["visibleSourceTokens"] for z in rs),
            totalTokensMean=mean(z["tokenTotals"]["input_tokens"] + z["tokenTotals"]["output_tokens"] for z in rs),
            wallSecondsMedian=median(z["elapsedMs"] for z in rs) / 1000,
        )
    study.write_once(
        out / "agent-behavior.json",
        dict(
            stage=d["stage"],
            metrics=metrics,
            episodes=results,
            note="Exact source-location coverage, where annotated. Other source text can also support an answer.",
        ),
    )
    for arm, values in metrics.items():
        print(
            arm,
            {k: values[k] for k in ("n", "stoppedAfterOpening", "twoFollowups", "gainedCompleteWitness", "supported")},
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", required=True)
    behavior(study.root_for(p.parse_args().stage))
