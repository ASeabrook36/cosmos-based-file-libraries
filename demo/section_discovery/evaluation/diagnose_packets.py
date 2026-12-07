"""Re-answer a bounded, predeclared set of discordant trials from their original evidence alone."""

import argparse
import concurrent.futures
from pathlib import Path

from quota_cli import check_login, encode, load, rate_limits, save
from run_hard import GuardedPilot
from run_pilot import ANSWER, answer_schema, check_source_values, opaque, original_rows, slug
from score_pilot import verification_receipts


def select(record):
    rows = {(v["id"], v["arm"], v["repeat"]): v for v in record["trials"]}
    selected = []
    for arm in ("headings", "descriptions"):
        for sign in (1, -1):
            candidates = []
            for question in record["questions"]:
                q = question["id"]
                differences = [int(rows[q, arm, i]["pass"]) - int(rows[q, "passages", i]["pass"]) for i in (1, 2)]
                net = sign * sum(differences)
                if net > 0:
                    rep = next(i for i in (1, 2) if differences[i - 1] == sign)
                    candidates.append((-net, q, rep))
            for _, q, rep in sorted(candidates)[:2]:
                selected.append({"id": q, "comparedWithPassages": arm, "direction": sign, "originalRepeat": rep})
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--study", type=Path, required=True, help="Study directory with corpus and evaluation subfolders"
    )
    parser.add_argument("--original-work", type=Path, required=True)
    parser.add_argument("--scorecard", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True, help="Fresh or matching private directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    args.questions = args.study / "evaluation/questions.json"
    args.gold = args.study / "evaluation/gold.json"
    args.descriptions = args.study / "descriptions.json"
    args.corpus = args.study / "corpus"
    args.seal = "freeze.json"
    args.followup_budget = 3
    runner = GuardedPilot(args)
    runner.gold = {q["id"]: q for q in load(args.gold)}
    selected = select(load(args.scorecard))
    jobs = sorted(
        {
            (c["id"], arm, c["originalRepeat"], draw)
            for c in selected
            for arm in ("passages", c["comparedWithPassages"])
            for draw in (1, 2)
        }
    )
    check_login()

    def attempt(job):
        q, arm, rep, draw = job
        key = (q, f"packet-{arm}-{rep}", draw)
        original = load(args.original_work / "answers" / (slug((q, arm, rep)) + ".json"))
        rows = {row["citation"]: row for row in original_rows(original)}
        check_source_values(rows.values(), args.corpus)
        # Canonical source order removes original rank, repeated text, action order and all generated metadata.
        entries = sorted(rows.values(), key=lambda s: (s["document"], s["start_line"], s["end_line"]))
        material = [{"citation": row["citation"], "text": row["text"]} for row in entries]
        prompt = (
            ANSWER
            + "\n"
            + encode(
                {
                    "question": original["question"],
                    "originalSources": material,
                    "tools": [],
                    "remainingFollowupCalls": 0,
                }
            )
        )
        response, receipt = runner.model(prompt, answer_schema([]), args.work / "decisions" / slug(key))
        answer = {
            "id": q,
            "question": original["question"],
            "answer": response["answer"],
            "observations": [{"result": {"sources": entries}}],
            "decisions": [receipt],
        }
        save(args.work / "answers" / (slug(key) + ".json"), answer)
        runner.grade(key)
        grade = load(args.work / "reviews" / opaque(key) / "final.json")
        return {
            "id": q,
            "originalArm": arm,
            "originalRepeat": rep,
            "draw": draw,
            "answer": answer["answer"],
            "sources": [r["citation"] for r in entries],
            "pass": grade["pass"],
            "adjudicated": grade["adjudicated"],
            "claims": grade["grade"]["claims"],
            "materialExtra": grade["grade"]["materialExtra"],
        }

    cases = []
    for i in range(0, len(jobs), 12):
        window = rate_limits()
        save(args.work / f"quota-{i}.json", window)
        if any(w["usedPercent"] >= 80 for w in (window.get("primary"), window.get("secondary")) if w):
            raise RuntimeError("Check remaining included quota before continuing")
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            cases.extend(pool.map(attempt, jobs[i : i + 12]))
    save(
        args.output,
        {
            "selection": selected,
            "method": (
                "Two independent final-answer attempts per distinct original evidence packet. "
                "Packets preserve original source text and citation ranges, deduplicate and sort by "
                "source coordinate, and exclude tool history and discovery text. Two blind reviewers "
                "and adjudication use the primary rubric."
            ),
            "cases": cases,
            "usage": {k: verification_receipts(args.work / k) for k in ("decisions", "reviews")},
            "azureSpendUSD": 0,
        },
    )
    print(f"Completed {len(cases)} evidence-only answers for {len(selected)} paired contrasts.")


if __name__ == "__main__":
    main()
