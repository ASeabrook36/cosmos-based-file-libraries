"""Join the prespecified changed-witness questions to the completed independently graded native answer pairs."""

from collections import defaultdict

from demo.library_transfer.eval import production_window_native as trial
from demo.library_transfer.eval import study


def run():
    change = study.read(trial.POOLED / "changed-witnesses.json")
    evidence = {
        (r["panel"], r["id"], r["arm"]): r for r in study.read(trial.POOLED / "evidence-distribution.json")["rows"]
    }
    filed = []
    summary = defaultdict(lambda: dict(n=0, narrow=0, large=0, gains=0, losses=0))
    for panel in trial.PANELS:
        d = trial.stage(panel)
        proof = {(r["id"], r["arm"]): r["deliveredProof"] for r in study.read(d / "source-replay.json")["rows"]}
        answers = {(r["id"], r["tier"], r["arm"]): r["answer"] for r in study.read(d / "answers.json")}
        grades = {(r["id"], r["tier"], r["arm"]): r for r in study.read(d / "reviews.json")["rows"]}
        selected = {r["id"]: r for r in change["cases"] if r["panel"] == panel}
        for (q, t, a), narrow in grades.items():
            if a != trial.ARMS[0]:
                continue
            other = trial.ARMS[1]
            large = grades[q, t, other]
            before, after = proof[q, a], proof[q, other]
            key = f"{before} -> {after}"
            z = summary[key]
            z["n"] += 1
            z["narrow"] += int(narrow["supported"])
            z["large"] += int(large["supported"])
            z["gains"] += int(large["supported"] and not narrow["supported"])
            z["losses"] += int(narrow["supported"] and not large["supported"])
            if q not in selected:
                continue
            assert (selected[q]["narrow"], selected[q]["large"]) == (before, after)
            filed.append(
                dict(
                    panel=panel,
                    id=q,
                    tier=t,
                    question=selected[q]["question"],
                    source=selected[q]["source"],
                    proof=[before, after],
                    gradedSupported=[narrow["supported"], large["supported"]],
                    reason=[narrow.get("reason"), large.get("reason")],
                    answers=[answers[q, t, a], answers[q, t, other]],
                    originalFilePresent=[evidence[panel, q, k]["originPresent"] for k in (a, other)],
                )
            )
    study.write_once(
        trial.POOLED / "witness-answer-join.json",
        dict(
            source=study.filehash(trial.POOLED / "changed-witnesses.json"),
            native=study.filehash(trial.POOLED / "results.json"),
            method="The source-coordinate changes were identified before native grades. Actual source "
            "exposure and fully cited answer quality are separate endpoints. All source-state groups are shown.",
            summaries=summary,
            nativeTraces=filed,
        ),
    )
    print(dict(summary), flush=True)


if __name__ == "__main__":
    run()
