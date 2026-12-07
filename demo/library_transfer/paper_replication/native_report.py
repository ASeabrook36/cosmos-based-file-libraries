"""Pair complete verified native answers by original paper and model, with source-only validity sensitivity."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.score import interval

from .native import ARMS, stage
from .selection import OUT


def load(panel):
    name = stage(panel)
    root = study.root_for(name)
    if not (root / "reviews.json").exists():
        return []
    design, packets = study.verify_seal(root)
    review = study.read(root / "reviews.json")
    assert review["answersSHA256"] == study.filehash(root / "answers.json")
    with study.context(root, name):
        study.answers(root, name, False, 4)
        study.grades(root, False, 4)
    src = {r["id"]: r for r in study.read(OUT / "results" / panel / "source-scores.json")}
    audited = {r["id"]: r["status"] for r in study.read(OUT / "source-audit" / "reviews.json")}
    answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(root / "answers.json")}
    out = []
    assert len(review["rows"]) == len(answers) == len(ARMS) * 2 * len(src)
    for g in review["rows"]:
        t, uid, arm = g["tier"], g["id"], g["arm"]
        a = answers[t, uid, arm]
        s = src[uid]
        pk = packets[uid][arm]
        out.append(
            dict(
                panel=panel,
                tier=t,
                id=uid,
                arm=arm,
                sourceValidity=audited[uid],
                stratum=s["stratum"],
                topic=s["topic"],
                correct=g["correct"],
                supported=g["supported"],
                sourceComplete=s["results"][arm + "/900"]["highlights"],
                input=a["usage"]["input_tokens"],
                cached=a["usage"]["cached_input_tokens"],
                output=a["usage"]["output_tokens"],
                total=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                sourceTokens=pk["tokens"],
                elapsed=a["elapsedMs"] / 1000,
                e2eSeconds=a["elapsedMs"] / 1000 + s["results"][arm + "/900"]["ms"] / 1000,
                promptSHA256=a["promptSHA256"],
                thread=a["thread"],
            )
        )
    return out


def summarize(data):
    out = []
    pairs = []
    groups = {
        "all": data,
        "source-audited valid": [r for r in data if r["sourceValidity"] == "valid"],
        "original core": [r for r in data if r["stratum"] != "explicit two-factor supplement"],
    }
    for s in sorted(set(r["stratum"] for r in data)):
        groups[s] = [r for r in data if r["stratum"] == s]
    for sub, items in groups.items():
        by = defaultdict(list)
        for x in items:
            by[x["tier"], x["arm"]].append(x)
        for (tier, arm), group in by.items():
            out.append(
                dict(
                    group=sub,
                    tier=tier,
                    arm=arm,
                    n=len(group),
                    correct=sum(v["correct"] for v in group),
                    supported=sum(v["supported"] for v in group),
                    fullSource=sum(v["sourceComplete"] for v in group),
                    input=sum(v["input"] for v in group),
                    cached=sum(v["cached"] for v in group),
                    output=sum(v["output"] for v in group),
                    meanTotal=round(mean(v["total"] for v in group), 1),
                    meanEvidence=round(mean(v["sourceTokens"] for v in group), 1),
                    medianAnswerSeconds=round(median(v["elapsed"] for v in group), 2),
                    medianE2ESeconds=round(median(v["e2eSeconds"] for v in group), 2),
                )
            )
            if arm == "authorSection":
                continue
            candidate = {r["id"]: r for r in by[tier, "authorSection"]}
            p = [(candidate[r["id"]], r) for r in group]
            assert len(p) == len(candidate)
            v = {}
            for k in ("correct", "supported"):
                d = [int(a[k]) - int(b[k]) for a, b in p]
                v[k] = dict(
                    wins=d.count(1),
                    losses=d.count(-1),
                    after=sum(a[k] for a, b in p),
                    before=sum(b[k] for a, b in p),
                    pp=round(100 * mean(d), 2),
                    interval=interval(d),
                )
            pairs.append(
                dict(
                    group=sub,
                    tier=tier,
                    control=arm,
                    n=len(p),
                    **v,
                    meanTotalTokenChange=round(mean(a["total"] - b["total"] for a, b in p), 1),
                    medianPairedSecondsChange=round(median(a["e2eSeconds"] - b["e2eSeconds"] for a, b in p), 2),
                    samePrompt=sum(a["promptSHA256"] == b["promptSHA256"] for a, b in p),
                )
            )
    return dict(arms=out, comparisons=pairs)


def costs(panel):
    root = study.root_for(stage(panel))
    records = []
    for p in sorted((root / "sessions").rglob("receipt.json")):
        r = study.read(p)
        u = r["usage"]
        phase = p.relative_to(root / "sessions").parts[0]
        records.append(
            dict(
                phase=phase,
                input=u["input_tokens"],
                cached=u["cached_input_tokens"],
                output=u["output_tokens"],
                attempts=len(r["attempts"]),
                seconds=sum(x["elapsedMs"] for x in r["attempts"]) / 1000,
            )
        )
    return {
        phase: dict(
            sessions=len(v),
            attempts=sum(x["attempts"] for x in v),
            input=sum(x["input"] for x in v),
            cached=sum(x["cached"] for x in v),
            output=sum(x["output"] for x in v),
            fullTokens=sum(x["input"] + x["output"] for x in v),
            sessionSeconds=round(sum(x["seconds"] for x in v), 1),
        )
        for phase in ("answer", "review")
        for v in [[x for x in records if x["phase"] == phase]]
    }


def main():
    panels = {label: rows for label in ("A", "B") if (rows := load(label))}
    if not panels:
        print("Waiting for the first complete independently verified panel.")
        return
    stats = {k: summarize(rows) for k, rows in panels.items()}
    bill = {k: costs(k) for k in panels}
    if len(stats) == 2:
        stats["both"] = summarize([x for rs in panels.values() for x in rs])
    dest = OUT / "results"
    suffix = "-".join(panels)
    study.write_once(dest / f"native-{suffix}.json", dict(stats=stats, costs=bill))
    md = [
        "# Fully supported answers from the unchanged scientific-paper readers",
        "The two Codex tiers received the original question and a maximum of 900 rendered source tokens. Each answer "
        "used a fresh session. Two independent graders used blinded case IDs and all available positive human "
        "references. A third reviewer decided disagreements. All sampled questions remain in the primary metric. "
        "The secondary set uses only original source keys marked valid in the pre-answer evidence audit.",
    ]
    for label, d in stats.items():
        md += [
            "## " + label,
            table(
                [
                    "Model",
                    "Reader",
                    "Correct",
                    "Fully supported",
                    "Mean source tokens",
                    "Mean all model tokens",
                    "Median end-to-end seconds",
                ],
                [
                    [
                        r["tier"],
                        r["arm"],
                        f"{r['correct']}/{r['n']}",
                        f"{r['supported']}/{r['n']}",
                        r["meanEvidence"],
                        r["meanTotal"],
                        r["medianE2ESeconds"],
                    ]
                    for r in d["arms"]
                    if r["group"] == "all"
                ],
            ),
            table(
                [
                    "Group",
                    "Model",
                    "Control",
                    "Direct vs control / N",
                    "Gains / losses",
                    "Net pp [95% paper interval]",
                    "Mean full token delta",
                    "Median paired seconds delta",
                ],
                [
                    [
                        r["group"],
                        r["tier"],
                        r["control"],
                        f"{v['after']} vs {v['before']} / {r['n']}",
                        f"{v['wins']} / {v['losses']}",
                        f"{v['pp']} {v['interval']}",
                        r["meanTotalTokenChange"],
                        r["medianPairedSecondsChange"],
                    ]
                    for r in d["comparisons"]
                    if r["group"] in ("all", "source-audited valid")
                    for v in [r["supported"]]
                ],
            ),
        ]
    md += [
        "## Total model use",
        table(
            ["Panel", "Phase", "Sessions", "Attempts", "Input", "Cached input", "Output", "Full tokens"],
            [
                [label, p, z["sessions"], z["attempts"], z["input"], z["cached"], z["output"], z["fullTokens"]]
                for label, g in bill.items()
                for p, z in g.items()
            ],
        ),
        "Serving includes the entire answering input and output. Research review use is listed separately. Timings "
        "include the observed local search and the native answer call under shared service load. They exclude blind "
        "grading. Differences resample original paper-level pairs within the selected scientific subareas.",
    ]
    (dest / f"native-{suffix}.md").write_text("\n\n".join(md) + "\n")
    print("Verified", list(panels))


if __name__ == "__main__":
    main()
