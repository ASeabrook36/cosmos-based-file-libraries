"""Summarize paired native outcomes and observed cost for any fully graded frozen stage."""

import argparse
from collections import Counter, defaultdict
from statistics import median

import study


def summarize(out):
    design, questions = study.verify_seal(out)
    answers = study.read(out / "answers.json")
    reviews = study.read(out / "reviews.json")["rows"]
    grades = {(r["tier"], r["arm"], r["id"]): r for r in reviews}
    groups = defaultdict(list)
    for a in answers:
        tier, arm, qid = a["tier"], a["arm"], a["id"]
        assert (tier, arm, qid) in grades
        groups[tier, arm].append((a, grades[tier, arm, qid], questions[qid]))
    metrics, pairs = [], []
    for (tier, arm), rows in sorted(groups.items()):
        usage = Counter()
        ms, toks, retrieved = [], [], []
        for a, _, q in rows:
            usage.update(a["usage"])
            ms.append(a["elapsedMs"])
            toks.append(a["usage"]["input_tokens"] + a["usage"]["output_tokens"])
            retrieved.append(q[arm]["tokens"] + sum(c["packet"]["tokens"] for c in a.get("followups", [])))
        metrics.append(
            dict(
                tier=tier,
                arm=arm,
                n=len(rows),
                fullSupport=sum(r["supported"] for _, r, _ in rows),
                correct=sum(r["correct"] for _, r, _ in rows),
                medianNativeMs=median(ms),
                meanNativeMs=sum(ms) / len(rows),
                providerTokens=dict(usage),
                meanFullTokens=sum(toks) / len(rows),
                meanSourceTokens=sum(retrieved) / len(rows),
                medianFullTokens=median(toks),
                followups=sum(a.get("followupCalls", 0) for a, _, _ in rows),
            )
        )
        for other in ("flat", "nearby"):
            if other == arm or other not in design["arms"]:
                continue
            for group in ("all", "genre", "kind"):
                counters = defaultdict(Counter)
                for a, r, q in rows:
                    base = grades[tier, other, a["id"]]
                    counts = counters[q[group] if group != "all" else "all"]
                    counts["n"] += 1
                    counts["wins"] += r["supported"] and not base["supported"]
                    counts["losses"] += base["supported"] and not r["supported"]
                pairs.extend(
                    dict(tier=tier, arm=arm, versus=other, group=group, level=k, **v) for k, v in counters.items()
                )
    result = dict(stage=design["stage"], metrics=metrics, paired=pairs)
    study.write_once(out / "outcomes.json", result)
    for m in metrics:
        print(
            m["tier"],
            m["arm"],
            f"{m['fullSupport']}/{m['n']} supported",
            round(m["meanFullTokens"]),
            "mean tokens",
            round(m["medianNativeMs"]),
            "median ms",
            m["followups"],
            "follow-ups",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", default="primary")
    summarize(study.root_for(p.parse_args().stage))
