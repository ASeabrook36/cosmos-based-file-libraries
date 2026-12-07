"""Estimate paired support, units-and-sign correctness and actual cost of two independent native financial panels."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import study

from demo.library_transfer.analysis import paired
from demo.library_transfer.reader.engine import tokens

OUT = study.root_for("native-financial-rows")


def register():
    design, packets = study.verify_seal(OUT)
    fixture = study.ROOT / design["fixture"]
    picks = study.read(fixture / "sample.json")["rows"]
    plans = {}
    for p in picks:
        q = packets[p["id"]]
        lines = (fixture / "corpus" / p["document"]).read_text().splitlines()
        table = []
        for line in lines[1:]:
            if not line.startswith("| "):
                break
            table.append(line)
        full = f"[{p['document']}:L2-L{len(table) + 1}]\n" + "\n".join(table)
        assert q["table_first900"]["text"] == full
        n = tokens(full)
        same = q["table_first160"]["text"] == full
        assert same == (n <= 160)
        plans[p["id"]] = dict(
            fullOriginalTableTokens=n, fitsOpening=same, route="table_first160" if same else "ranked_rows160"
        )
    path = OUT / "source-routing-plan.json"
    if not path.exists():
        assert not (OUT / "reviews.json").exists()
    study.write_once(
        path,
        dict(
            freezeSHA256=study.filehash(OUT / "freeze.json"),
            codeSHA256=study.filehash(Path(__file__)),
            criteria="Report the registered all-question comparison first. For the secondary source-only policy, "
            "return the whole original table if it fits the 160-token opening and ranked rows otherwise. "
            "The gate uses original table size and is fixed before any grades are opened.",
            secondary="Also report direct readers within the above-cap and within-cap source subsets.",
            plans=plans,
        ),
    )
    return plans


def metrics(rows):
    return dict(
        n=len(rows),
        correct=sum(z["correct"] for z in rows),
        supported=sum(z["supported"] for z in rows),
        signedValueAndUnitsCorrect=sum(z["decision"]["facts"][0]["correct"] for z in rows),
        signedValueAndUnitsSupported=sum(z["decision"]["facts"][0]["supported"] for z in rows),
        citedOperandsSupported=sum(z["decision"]["facts"][1]["supported"] for z in rows),
        meanSourceTokens=mean(z["tokens"] for z in rows),
        meanFullTokens=mean(z["usage"]["input_tokens"] + z["usage"]["output_tokens"] for z in rows),
        meanUncachedInputTokens=mean(z["usage"]["input_tokens"] - z["usage"]["cached_input_tokens"] for z in rows),
        medianNativeSeconds=median(z["elapsedMs"] for z in rows) / 1000,
    )


def run():
    plan = register()
    d, qs = study.verify_seal(OUT)
    grades = {(z["tier"], z["id"], z["arm"]): z for z in study.read(OUT / "reviews.json")["rows"]}
    answers = study.read(OUT / "answers.json")
    rows = []
    for a in answers:
        i, t, arm = a["id"], a["tier"], a["arm"]
        z = {
            **a,
            **grades[t, i, arm],
            "genre": qs[i]["genre"],
            "tokens": qs[i][arm]["tokens"],
            "small": plan[i]["fitsOpening"],
        }
        rows.append(z)
        if arm == plan[i]["route"]:
            rows.append({**z, "arm": "table_or_rows160"})
    source = {p["id"]: p["document"] for p in study.read(study.ROOT / d["fixture"] / "sample.json")["rows"]}
    cohorts = {}
    for cohort, rs in [
        ("all", rows),
        ("largerThan160", [z for z in rows if not z["small"]]),
        ("fits160", [z for z in rows if z["small"]]),
    ] + [(g, [z for z in rows if z["genre"] == g]) for g in sorted({z["genre"] for z in rows})]:
        matches = defaultdict(dict)
        by_arm = defaultdict(list)
        by_tier = defaultdict(list)
        for z in rs:
            matches[z["tier"], z["id"]][z["arm"]] = z
            by_arm[z["arm"]].append(z)
            by_tier[z["tier"], z["arm"]].append(z)
        cohorts[cohort] = dict(
            questions=len({z["id"] for z in rs}),
            arms={a: metrics(v) for a, v in by_arm.items()},
            byTier=[dict(tier=t, arm=a, **metrics(v)) for (t, a), v in sorted(by_tier.items())],
            comparisons={
                f"{a} vs {b}": paired(matches, b, a, source)
                for a in ["ranked_rows160", "table_or_rows160"]
                for b in ["table_first160", "table_first900"]
            },
        )
    study.write_once(
        OUT / "paired-financial-results.json",
        dict(
            sourceRoutingSHA256=study.filehash(OUT / "source-routing-plan.json"),
            answersSHA256=study.filehash(OUT / "answers.json"),
            reviewsSHA256=study.filehash(OUT / "reviews.json"),
            cohorts=cohorts,
        ),
    )
    for k, c in cohorts.items():
        print(
            k,
            {
                a: (
                    m["supported"],
                    m["n"],
                    m["correct"],
                    round(m["meanSourceTokens"]),
                    round(m["meanFullTokens"]),
                    round(m["medianNativeSeconds"], 1),
                )
                for a, m in c["arms"].items()
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["register", "report"])
    if p.parse_args().action == "register":
        z = register()
        print(len(z), "tables,", sum(v["fitsOpening"] for v in z.values()), "whole tables fit 160.")
    else:
        run()
