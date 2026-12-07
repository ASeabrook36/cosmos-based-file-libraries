"""Show latency with all captured provider attempts and the secondary successful-attempt comparison."""

import argparse
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.eval import doc2dial_neighbor_total as combined
from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import study


def summarize(rows):
    if not rows:
        return {}
    all_seconds = [r["allAttemptMs"] / 1000 for r in rows]
    final_seconds = [r["finalAttemptMs"] / 1000 for r in rows]
    return dict(
        sessions=len(rows),
        physicalAttempts=sum(r["tries"] for r in rows),
        sessionsRequiringRetries=sum(r["tries"] > 1 for r in rows),
        earlierAttemptsWithZeroCompletedTurns=sum(r["tries"] - 1 for r in rows),
        meanFullAttemptSeconds=mean(all_seconds),
        meanFinalAttemptSeconds=mean(final_seconds),
        p50p95FullAttemptSeconds=np.quantile(all_seconds, [0.5, 0.95]).tolist(),
        p50p95FinalAttemptSeconds=np.quantile(final_seconds, [0.5, 0.95]).tolist(),
        earlierAttemptSeconds=sum(all_seconds) - sum(final_seconds),
        meanFullProviderTokens=mean(r["totalTokens"] for r in rows),
    )


def run(which):
    dest = trial.STAGES[which]
    design, packets = study.verify_seal(dest)
    answers = study.read(dest / "answers.json")
    source = study.read(dest / "fixture/gold.json")
    by_genre = {q["id"]: q["genre"] for q in source}
    rows = []
    for a in answers:
        arm = a["arm"]
        qid = a["id"]
        original = study.root_for(a["reusedFrom"]) if a.get("reusedFrom") else dest
        path = original / "sessions" / a["receipt"] / "receipt.json"
        receipt = study.read(path)
        recs = receipt["attempts"]
        prompt = study.native.prompt(packets[qid]["question"], packets[qid][arm]["text"])
        assert a["promptSHA256"] == receipt["inputSHA256"] == study.qc.digest(prompt.encode())
        assert len(recs) > 0 and all(s["completedTurns"] == 0 for s in recs[:-1]) and recs[-1]["completedTurns"] == 1
        assert a["elapsedMs"] == sum(s["elapsedMs"] for s in recs) and receipt["usage"] == a["usage"]
        rows.append(
            dict(
                id=qid,
                arm=arm,
                tier=a["tier"],
                agency=by_genre[qid],
                orderInGroup=a["orderInGroup"],
                promptSHA256=a["promptSHA256"],
                receiptSHA256=study.filehash(path),
                tries=len(recs),
                allAttemptMs=a["elapsedMs"],
                finalAttemptMs=recs[-1]["elapsedMs"],
                totalTokens=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                reused=a.get("reusedFrom"),
            )
        )
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["id"], r["tier"]].append(r)
    assert all({s["arm"] for s in case} == set(design["arms"]) for case in grouped.values())
    no_retry = {key for key, case in grouped.items() if all(s["tries"] == 1 for s in case)}
    analysis = []
    for label in ("all", "luna", "sol", "all-six-first-attempt"):
        subset = [
            r
            for r in rows
            if label == "all"
            or r["tier"] == label
            or (label == "all-six-first-attempt" and (r["id"], r["tier"]) in no_retry)
        ]
        analysis.append(
            dict(cohort=label, byArm={arm: summarize([r for r in subset if r["arm"] == arm]) for arm in design["arms"]})
        )
    receipt = combined.DEST / f"provider-attempt-cost-{which}.json"
    study.write_once(
        receipt,
        dict(
            input=study.filehash(dest / "answers.json"),
            timing=(
                "Elapsed time inside each provider command. The full measure sums every captured attempt, including "
                "timeouts. It excludes wait outside the command, grading, and retrieval. The final-attempt sensitivity "
                "can include provider-internal automatic wait and retries. Each paired first-attempt-only case "
                "retained all six original treatment arms."
            ),
            caseCount=len(grouped),
            casesWhereAllSixFinishedOnFirstPhysicalAttempt=len(no_retry),
            timeByArmAndTier=analysis,
            attemptCountsPerTurn=dict(Counter(r["tries"] for r in rows)),
            rows=rows,
        ),
    )
    print(which, len(rows), "verified timing receipts", len(no_retry), "fully first-attempt case pairs", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cohort", choices=trial.STAGES)
    run(cli.parse_args().cohort)
