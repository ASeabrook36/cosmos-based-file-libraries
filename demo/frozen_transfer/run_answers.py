"""Answer each held-out question from one blinded frozen packet using the signed-in Codex subscription."""

import argparse
import itertools
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.reference_follow import run_trial as runner  # noqa: E402

qc = runner.qc
RECORDS = ROOT / "records/frozen-transfer-20261206"
ARMS = ("passages", "nearby", "structure")
INSTRUCTIONS = (
    "Answer the question concisely using only the source excerpts provided. Include every requested fact supported "
    "by those excerpts. Cite the original document name and line or line range beside each factual claim. "
    "If the excerpts cannot establish part of the answer, state which part. Use no tools or outside knowledge. "
    "Return your answer in the supplied JSON format."
)


def prompt(row):
    return f"{INSTRUCTIONS}\n\nQuestion\n{row['question']}\n\nSource excerpts\n{row['packet']}"


def jobs(rows):
    by_id = {}
    for row in rows:
        if row["arm"] not in ARMS or not re.fullmatch("[A-Za-z]+[0-9]+", row["id"]) or not row["packet"]:
            raise ValueError("Invalid arm, question ID or empty evidence packet")
        arms = by_id.setdefault(row["id"], {})
        if row["arm"] in arms or (arms and row["question"] != next(iter(arms.values()))["question"]):
            raise ValueError("Duplicate arm or mismatched question")
        arms[row["arm"]] = row
    orders = list(itertools.permutations(ARMS))
    groups = {}
    for qid, arms in sorted(by_id.items()):
        if set(arms) != set(ARMS):
            raise ValueError(f"Incomplete matched set for {qid}")
        groups.setdefault(re.match(r"[A-Za-z]+", qid)[0], []).append(qid)
    rng = random.Random(20261206)
    for ids in groups.values():
        rng.shuffle(ids)
    for i, bucket in enumerate(itertools.zip_longest(*groups.values())):
        for j, qid in enumerate(bucket):
            if qid:
                for arm in orders[(i + 3 * j) % len(orders)]:
                    yield by_id[qid][arm]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=Path, default=RECORDS / "packets.json")
    parser.add_argument("--records", type=Path, default=RECORDS)
    parser.add_argument("--work", type=Path, default=Path("/private/tmp/fli-frozen-transfer-answers-20261206"))
    args = parser.parse_args()
    rows = list(jobs(qc.load(args.packets)))
    if not rows:
        raise ValueError("No packets to answer")
    args.work = args.work.resolve()
    (args.work / "neutral").mkdir(parents=True, exist_ok=True)
    plan = {
        "model": runner.MODEL,
        "reasoning": "medium",
        "instructions": INSTRUCTIONS,
        "conditionOrder": [{"id": row["id"], "arm": row["arm"]} for row in rows],
        "packetsSHA256": qc.digest(args.packets.read_bytes()),
        "scriptSHA256": qc.digest(Path(__file__).read_bytes()),
        "quotaGuardUsedPercent": runner.prior.USAGE_CEILING,
    }
    lock = args.records / "answer-plan.json"
    if lock.exists() and qc.load(lock) != plan:
        raise ValueError("Answer plan differs from the saved plan")
    qc.save(lock, plan)
    qc.check_login()
    results = []
    for position, row in enumerate(rows, 1):
        folder = args.work / "sessions" / f"{position:03}"
        question_prompt = prompt(row)
        if folder.exists():
            if not (folder / "receipt.json").is_file():
                raise ValueError(f"Interrupted session {position}. Inspect raw events before resuming.")
            receipt = qc.load(folder / "receipt.json")
        else:
            receipt, _ = runner.call_model(args.work, folder, question_prompt, runner.FINAL)
        if receipt["inputSHA256"] != qc.digest(question_prompt.encode()) or receipt["model"] != runner.MODEL:
            raise ValueError("Model or prompt mismatch in persisted receipt")
        status = receipt.get("failure", "answered")
        if status == "transport_exhausted":
            raise RuntimeError(f"Model transport failed before answering session {position}. See {folder}")
        results.append(
            {
                "id": row["id"],
                "arm": row["arm"],
                "order": position,
                "question": row["question"],
                "answer": (receipt["decision"] or {}).get("answer", ""),
                "status": status,
                "model": receipt["model"],
                "elapsedMs": sum(attempt["elapsedMs"] for attempt in receipt["attempts"]),
                "usage": receipt["usage"],
                "packetSHA256": qc.digest(row["packet"].encode()),
                "promptSHA256": receipt["inputSHA256"],
                "receipt": receipt,
            }
        )
        qc.save(args.records / "answers.json", results)
        print(f"{position}/{len(rows)} {row['id']} {row['arm']} {status}", flush=True)
    (used,) = {row["model"] for row in results}
    print(f"Finished {len(results)} sessions with {used}", flush=True)


if __name__ == "__main__":
    main()
