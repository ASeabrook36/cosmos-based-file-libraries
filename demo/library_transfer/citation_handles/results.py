"""Compare exact-source citation displays and quantify changes when original answers are regraded."""

import argparse
from collections import Counter
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import confirm, trial


def run(name):
    out = study.root_for(name)
    design, packets = study.verify_seal(out)
    base = study.root_for(design["reusedStage"])
    grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    old = {(r["tier"], r["id"], r["arm"]): r for r in study.read(base / "reviews.json")["rows"]}
    arows = study.read(out / "answers.json")
    original = {(r["tier"], r["id"], r["arm"]): r for r in study.read(base / "answers.json")}
    bindings = study.read(out / "bindings.json")
    fixtures = study.read(study.ROOT / design["fixture"] / "gold.json")
    scopes = {}
    for q in fixtures:
        docs = sorted({s["document"] for fact in q["facts"] for s in fact.get("evidence", []) if "document" in s})
        scopes[q["id"]] = "|".join(docs) if docs else q["id"]
    rows = {}
    rereview = {arm: Counter() for arm in ("flat", "nearby")}
    for a in arows:
        t, q, arm = a["tier"], a["id"], a["arm"]
        packet = packets[q]
        control = trial.ARMS["ordinary"][arm][0]
        assert packet[arm]["sources"] == packet[control]["sources"]
        g = grades[t, q, arm]
        if arm in rereview:
            assert a["thread"] == original[t, q, arm]["thread"]
            rereview[arm][f"{old[t, q, arm]['supported']} -> {g['supported']}"] += 1
        rows.setdefault((t, q), {})[arm] = dict(
            supported=g["supported"],
            correct=g["correct"],
            genre=packet["genre"],
            usage=a["usage"],
            seconds=a["elapsedMs"] / 1000,
            evidenceTokens=packet[arm]["tokens"],
            actualHandles=bool(bindings[q][arm]["targets"]),
            fallback=bindings[q][arm]["fallback"],
        )
    groups = {"all": rows}
    for t in study.native.MODELS:
        groups[t] = {k: v for k, v in rows.items() if k[0] == t}
    results = {}
    for label, pairs in groups.items():
        by = {}
        for arm in design["arms"]:
            rr = [z[arm] for z in pairs.values()]
            by[arm] = dict(
                n=len(rr),
                supported=sum(r["supported"] for r in rr),
                correct=sum(r["correct"] for r in rr),
                actualHandles=sum(r["actualHandles"] for r in rr),
                fallback=sum(r["fallback"] for r in rr),
                meanEvidence=mean(r["evidenceTokens"] for r in rr),
                meanInput=mean(r["usage"]["input_tokens"] for r in rr),
                meanOutput=mean(r["usage"]["output_tokens"] for r in rr),
                medianSeconds=median(r["seconds"] for r in rr),
            )
        results[label] = dict(
            arms=by,
            flatToHandle=paired(pairs, "flat", "flatHandle", scopes),
            nearbyToHandle=paired(pairs, "nearby", "nearHandle", scopes),
        )
    study.write_once(
        out / "same-evidence-results.json",
        dict(
            results=results,
            sameResponsesRegraded=rereview,
            reviews=study.filehash(out / "reviews.json"),
            parentReviews=study.filehash(base / "reviews.json"),
            limitation="Both arms were graded against identical explicit source coordinates. Grouping and the citation "
            "instruction also changed. Original control answers reused their exact model responses. Different "
            "scores under the original source display and the neutral grading display are reported separately.",
        ),
    )
    print(name, {k: (v["supported"], v["correct"]) for k, v in results["all"]["arms"].items()}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=confirm.STAGES)
    run(cli.parse_args().stage)
