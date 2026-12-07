"""Blind factual review of final answers, run only after serial timing is complete."""

import argparse
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run_trial as live
from score_trial import FIXTURE, HERE, LONG_RECORD, RECORD, ROOT, canonical, digest, load

JUDGE = "gpt-6.2-sol"
OUTPUT = ROOT / "records/local-structure-visibility-answer-review-20261204.json"
LONG_OUTPUT = ROOT / "records/local-structure-visibility-long-answer-review-20261204.json"
RULES = (
    "Evaluate each candidate answer independently for factual correctness. Each case gives the question and "
    "the required original-source facts. Mark each fact true only if the answer conveys the required meaning "
    "accurately, including relevant conditions and exceptions. Accept synonyms and equivalent concise wording. "
    "An accurate abstention about missing context does not state a requested answerable fact. Assess meaning, "
    "not writing or citation format. Flag materialError only for a materially incorrect additional assertion. "
    "Omissions are covered by individual fact flags. Return the exact case ID and one Boolean in the supplied "
    "fact order for every case, plus a short concrete reason. Do not compare answers to one another."
)
ROLES = [
    "You are an independent fact reviewer.",
    "You are a second independent reviewer checking the meaning against the original records.",
    "Make an independent adjudication of the supplied cases.",
]
BOOL = {"type": "boolean"}
SCHEMA = live.qc.field_schema(
    {
        "cases": {
            "type": "array",
            "items": live.qc.field_schema(
                {
                    "id": {"type": "string"},
                    "correct": {"type": "array", "items": BOOL},
                    "materialError": BOOL,
                    "reason": {"type": "string"},
                }
            ),
        }
    }
)


def blind_cases(record, fixture):
    gold = {r["id"]: r for r in load(fixture / "evaluation/gold.json")}
    cases, jobs, by_question = {}, {}, defaultdict(list)
    for t in record["trials"]:
        qid, arm, repeat = t["id"], t["arm"], t["repeat"]
        # Give verbatim duplicates for the same question one review, avoiding inconsistent labels.
        text = t["answer"].strip()
        uid = digest(canonical(["visibility-review-4", qid, text]))[:14]
        jobs[(qid, arm, repeat)] = uid
        if uid in cases:
            assert cases[uid]["answer"] == text and cases[uid]["question"] == t["question"]
            continue
        by_question[qid].append(uid)
        cases[uid] = {
            "id": uid,
            "question": t["question"],
            "answer": text,
            "facts": [
                {
                    "fact": c["fact"],
                    "originalQuotes": list(dict.fromkeys(s["quote"] for p in c["alternatives"] for s in p)),
                }
                for c in gold[qid]["claims"]
            ],
        }
    return cases, jobs, by_question


def batches(groups, role):
    # Each batch contains at most one answer to a given question.
    rng = random.Random(12704 + role)
    groups = [list(g) for g in groups.values() if g]
    for ids in groups:
        rng.shuffle(ids)
    batches_out = []
    while groups:
        rng.shuffle(groups)
        layer = [ids.pop() for ids in groups]
        batches_out.extend(layer[i : i + 4] for i in range(0, len(layer), 4))
        groups = [ids for ids in groups if ids]
    return batches_out


def run(record, fixture, folder, launch, workers, published=None):
    cases, jobs, groups = blind_cases(record, fixture)
    grades = defaultdict(list)
    receipts = []

    def review(task):
        role, n, ids = task
        prompt = ROLES[role] + "\n" + RULES + "\n" + live.qc.encode([cases[i] for i in ids])
        target = folder / "grades" / f"reviewer-{role + 1}-{n:02d}"
        if published is None:
            if not (target / "receipt.json").exists():
                if not launch:
                    raise ValueError("Missing blind grading receipt")
                live.call_model(folder, target, prompt, SCHEMA, model=JUDGE)
            receipt = load(target / "receipt.json")
            assert (target / "input.txt").read_text() == prompt
            for attempt in receipt["attempts"]:
                number = attempt["n"]
                event_file = target / f"events-{number}.jsonl"
                assert digest(event_file.read_bytes()) == attempt["eventsSHA256"]
                events = live.events(event_file)
                completed = [ev["usage"] for ev in events if ev["type"] == "turn.completed"]
                if number == len(receipt["attempts"]):
                    assert completed == [receipt["usage"]]
                    assert [ev["thread_id"] for ev in events if ev["type"] == "thread.started"] == [receipt["thread"]]
                    output = target / f"reply-{number}.json"
                    assert digest(output.read_bytes()) == receipt["outputSHA256"]
                    assert load(output) == receipt["decision"]
                else:
                    assert not completed
        else:
            receipt = published[role + 1, tuple(ids)]
        assert receipt["model"] == JUDGE and receipt["inputSHA256"] == digest(prompt.encode())
        assert receipt["schemaSHA256"] == digest(canonical(SCHEMA))
        results = receipt["decision"]["cases"]
        assert len(ids) == len(results) and {x["id"] for x in results} == set(ids)
        for result in results:
            assert len(result["correct"]) == len(cases[result["id"]]["facts"])
        return {"role": role + 1, "ids": ids, "receipt": receipt}

    for role in range(len(ROLES)):
        if role == 2:
            contested = {k for k, vs in grades.items() if flags(vs[0]) != flags(vs[1])}
            groups = {q: [i for i in ids if i in contested] for q, ids in groups.items()}
        tasks = [(role, n, ids) for n, ids in enumerate(batches(groups, role), 1)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for reviewed in pool.map(review, tasks):
                receipts.append(reviewed)
                for result in reviewed["receipt"]["decision"]["cases"]:
                    grades[result["id"]].append(result)
    assert len(set(r["receipt"]["thread"] for r in receipts)) == len(receipts)
    rows = []
    for (q, arm, rep), uid in jobs.items():
        vs = grades[uid]
        final = vs[-1] if len(vs) == 3 else vs[0]
        rows.append(
            {
                "id": q,
                "arm": arm,
                "repeat": rep,
                "blindId": uid,
                "pass": all(final["correct"]) and not final["materialError"],
                "grade": final,
            }
        )
    return {
        "trialSHA256": digest(canonical(record)),
        "instructions": RULES,
        "judge": JUDGE,
        "uniqueAnswers": len(cases),
        "adjudicated": sum(len(v) == 3 for v in grades.values()),
        "reviews": receipts,
        "rows": rows,
    }


def flags(g):
    return g["correct"], g["materialError"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path)
    cli.add_argument("--long", action="store_true", help="Grade the longer-document transfer")
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    cli.add_argument("--run", action="store_true", help="Launch missing blind reviews using included Codex quota")
    opts = cli.parse_args()
    record = load(LONG_RECORD if opts.long else RECORD)
    fixture = HERE / "long_fixture" if opts.long else FIXTURE
    default_work = live.WORK.with_name("fli-structure-visibility-long-20261204") if opts.long else live.WORK
    folder = opts.work or default_work / "blind-review"
    out = LONG_OUTPUT if opts.long else OUTPUT
    assert len(record["trials"]) == len(record["freeze"]["schedule"])
    if opts.run:
        live.qc.check_login()
        (folder / "neutral").mkdir(parents=True, exist_ok=True)
    published = None
    if not opts.run and opts.work is None:
        published = {(r["role"], tuple(r["ids"])): r["receipt"] for r in load(out)["reviews"]}
    result = run(record, fixture, folder, opts.run, opts.workers, published)
    if opts.run:
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    else:
        assert load(out) == result
    print({a: sum(r["pass"] for r in result["rows"] if r["arm"] == a) for a in live.ARMS})


if __name__ == "__main__":
    main()
