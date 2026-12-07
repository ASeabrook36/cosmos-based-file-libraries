"""Source-only secondary tests of a universally available root and a question-only budget cue."""

import json
import re
from statistics import mean

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save, sha

from .score import interval
from .trial import HERE, OUT, PAPERS

CUES = set(
    "main overall primary contribution contributions novel novelty limitation limitations future conclusion "
    "conclusions finding findings takeaway takeaways insight insights objective objectives".split()
)
ARMS = (
    "fixed500",
    "fixed5000",
    "leafOnly",
    "authorSection",
    "authorAllLevels",
    "authorTree",
    "matchedTree",
    "fixedTree",
)


def rootrow(row, arm, cap):
    name = "paperIfFitsElse500" if row["wholeCost"] <= cap else arm
    return row["results"][f"{name}/{cap}"]


def seal():
    q = json.loads((PAPERS / "selection.json").read_text())["questions"]
    choices = {v["id"]: bool(CUES & set(re.findall(r"[a-z]+", v["question"].casefold()))) for v in q}
    save(
        OUT / "budget-policy-lock.json",
        dict(
            protocol=sha(HERE / "budget-policy.md"),
            code=sha(HERE / "budget_policy.py"),
            primary=sha(OUT / "lock.json"),
            routing=choices,
        ),
    )
    return choices


def run():
    choice = seal()
    rows = json.loads((OUT / "scores.json").read_text())
    frac = mean(choice.values())
    md = [
        "# Whole-paper fallback and a variable reading budget",
        f"The larger allowance was assigned to {sum(choice.values())} of {len(choice)} original questions by the "
        "prespecified words in the user request. All figures use the same 85 frozen packets and 70 exact text labels. "
        "The expected uniform allocation grants the same number of large allowances irrespective of question text.",
    ]
    full = []
    policies = []
    for arm in ARMS:
        for cap in (900, 5500):
            true = [rootrow(r, arm, cap) for r in rows]
            base = [r["results"][f"{arm}/{cap}"] for r in rows]
            valid = [
                (a["highlights"], b["highlights"])
                for a, b in zip(true, base, strict=True)
                if a["highlights"] is not None
            ]
            ds = [int(a) - int(b) for a, b in valid]
            full.append(
                dict(
                    arm=arm,
                    cap=cap,
                    root=sum(a for a, b in valid),
                    original=sum(b for a, b in valid),
                    n=len(ds),
                    rootWins=ds.count(1),
                    rootLosses=ds.count(-1),
                    rootTokens=round(mean(a["tokens"] for a in true)),
                    originalTokens=round(mean(a["tokens"] for a in base)),
                )
            )
        vals = []
        for r in rows:
            a, b = rootrow(r, arm, 900), rootrow(r, arm, 5500)
            z = b if choice[r["id"]] else a
            vals.append((a, b, z))
        vv = [x for x in vals if x[0]["highlights"] is not None]
        d = [float(z["highlights"]) - ((1 - frac) * a["highlights"] + frac * b["highlights"]) for a, b, z in vv]
        policies.append(
            dict(
                arm=arm,
                n=len(d),
                low=sum(a["highlights"] for a, b, z in vv),
                high=sum(b["highlights"] for a, b, z in vv),
                routed=sum(z["highlights"] for a, b, z in vv),
                expected=round(sum((1 - frac) * a["highlights"] + frac * b["highlights"] for a, b, z in vv), 2),
                ppAgainstUniform=round(100 * mean(d), 2),
                interval=interval(d),
                lowTokens=round(mean(a["tokens"] for a, b, z in vals)),
                highTokens=round(mean(b["tokens"] for a, b, z in vals)),
                actualTokens=round(mean(z["tokens"] for a, b, z in vals)),
                expectedTokens=round(mean((1 - frac) * a["tokens"] + frac * b["tokens"] for a, b, z in vals)),
            )
        )
    md += [
        "## A document root for every representation",
        table(
            [
                "Arm",
                "Cap",
                "With root / original full proofs",
                "Paired gains / losses",
                "Mean tokens with root / original",
            ],
            [
                [
                    r["arm"],
                    r["cap"],
                    f"{r['root']} / {r['original']}",
                    f"{r['rootWins']} / {r['rootLosses']}",
                    f"{r['rootTokens']} / {r['originalTokens']}",
                ]
                for r in full
            ],
        ),
        "## Does a larger allowance go to the questions that gain most?",
        table(
            [
                "Arm with common root",
                "Always 900",
                "Always 5,500",
                "Cue-routed",
                "Uniform expected",
                "Cue vs uniform pp [95%]",
                "Mean tokens, cue / uniform",
            ],
            [
                [
                    r["arm"],
                    r["low"],
                    r["high"],
                    r["routed"],
                    r["expected"],
                    f"{r['ppAgainstUniform']} {r['interval']}",
                    f"{r['actualTokens']} / {r['expectedTokens']}",
                ]
                for r in policies
            ],
        ),
        "A fixed number of high allowances does not force identical actual tokens. Original paper length and how "
        "fully a reader fills a packet determine the amount consumed. The sharp/synthesis classifications and "
        "real document structure do not enter the wording-based routing decision. A comparison between always-small "
        "and always-large answers a different question from a fixed average reading budget.",
    ]
    save(OUT / "budget-policy-results.json", dict(root=full, routing=policies))
    (OUT / "budget-policy.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    import sys

    if "--seal" in sys.argv:
        seal()
    else:
        run()
