"""Compare actual model resource use within each native financial question and measure the visible prompt separately."""

from collections import defaultdict
from statistics import mean
from unittest.mock import patch

import native_financial_rows as trial
import study
from paired_resource_costs import estimate

from demo.library_transfer.reader.engine import tokens


def run():
    out = trial.OUT
    d, qs = study.verify_seal(out)
    plans = study.read(out / "source-routing-plan.json")["plans"]
    docs = {p["id"]: p["document"] for p in study.read(study.ROOT / d["fixture"] / "sample.json")["rows"]}
    genres = {i: q["genre"] for i, q in qs.items()}
    episodes = defaultdict(dict)
    with patch.object(study.native, "INSTRUCTION", trial.INSTRUCTION):
        for a in study.read(out / "answers.json"):
            q, arm = qs[a["id"]], a["arm"]
            prompt = study.native.prompt(q["question"], q[arm]["text"])
            assert study.qc.digest(prompt.encode()) == a["promptSHA256"]
            z = dict(
                **a,
                followupCalls=0,
                visibleEstimate=tokens(prompt) + tokens(a["answer"]),
                sourceTokens=q[arm]["tokens"],
            )
            episodes[a["tier"], a["id"]][arm] = z
            if arm == plans[a["id"]]["route"]:
                episodes[a["tier"], a["id"]]["table_or_rows160"] = z
    results = {}
    for label, chosen in [
        ("all", episodes),
        ("largerThan160", {k: v for k, v in episodes.items() if not plans[k[1]]["fitsOpening"]}),
    ]:
        measurements = {}
        for arm in ["table_first160", "ranked_rows160", "table_first900", "table_or_rows160"]:
            rows = [z[arm] for z in chosen.values()]
            measurements[arm] = dict(
                n=len(rows),
                meanSourceTokens=mean(z["sourceTokens"] for z in rows),
                meanVisibleRequestAndAnswerTokens=mean(z["visibleEstimate"] for z in rows),
            )
        contrasts = {
            f"{a} vs {b}": estimate(chosen, docs, genres, a, b)
            for a in ["ranked_rows160", "table_or_rows160"]
            for b in ["table_first160", "table_first900"]
        }
        results[label] = dict(arms=measurements, comparisons=contrasts)
    study.write_once(
        out / "paired-financial-costs.json",
        dict(
            results=results,
            answersSHA256=study.filehash(out / "answers.json"),
            freezeSHA256=study.filehash(out / "freeze.json"),
            interpretation="Within-question paired measurements from "
            "a shared inference provider and host. Visible prompt and answer tokens are cl100k estimates. Provider "
            "totals include cached input. Source lookup was completed before each model session.",
        ),
    )
    for k, z in results["all"]["comparisons"].items():
        m = z["measurements"]
        print(
            k,
            {
                a: (round(m[a]["totalPercentDifference"], 2), [round(x, 2) for x in m[a]["sourceCluster95Percent"]])
                for a in ["nativeSeconds", "fullProviderTokens"]
            },
        )


if __name__ == "__main__":
    run()
