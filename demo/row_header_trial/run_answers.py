"""Run or replay blinded, counterbalanced answers from two subscription-only Codex models."""

import argparse
import json
import random
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.reference_follow import run_trial as runner  # noqa: E402

qc = runner.qc
RECORDS = ROOT / "records/row-header-trial-20261206"
WORK = Path("/private/tmp/fli-row-header-trial-20261206")
MODELS = {"luna": "gpt-6-luna", "sol": "gpt-6.2-sol"}
ARMS = ("current", "linked")
INSTRUCTIONS = (
    "Answer the question concisely using only the source excerpts provided. Include every requested fact supported "
    "by those excerpts. Cite the evidence for each claim using a supplied citation identifier or the original "
    "document name and line or line range. If the excerpts cannot establish part of the answer, say which part. "
    "Use no tools or outside knowledge. Return your answer in the supplied JSON format."
)


def prompt(row):
    return f"{INSTRUCTIONS}\n\nQuestion\n{row['question']}\n\nSource excerpts\n{row['packet']}"


def schedule(rows, tier):
    pairs = {}
    for row in rows:
        if not all(row.get(k) for k in ("id", "arm", "question", "packet")) or row["arm"] not in ARMS:
            raise ValueError("Invalid or empty packet")
        pair = pairs.setdefault(row["id"], {})
        if row["arm"] in pair:
            raise ValueError(f"Duplicate packet {row['id']} {row['arm']}")
        pair[row["arm"]] = row
    if not pairs:
        raise ValueError("Empty experiment")
    ids = sorted(pairs)
    random.Random(20261206).shuffle(ids)
    jobs = []
    for i, qid in enumerate(ids):
        pair = pairs[qid]
        if set(pair) != set(ARMS) or len({r["question"] for r in pair.values()}) != 1:
            raise ValueError(f"Unmatched question {qid}")
        jobs.extend(pair[arm] for arm in (ARMS if i % 2 == 0 else reversed(ARMS)))
    return jobs if tier == "luna" else list(reversed(jobs))


def check_archive(archive, answers, rows, model):
    threads = set()
    names = set()
    with ZipFile(archive) as traces:
        for order, (a, row) in enumerate(zip(answers, rows, strict=True), 1):
            rec = a["receipt"]
            assert a["id"] == row["id"] and a["arm"] == row["arm"] and a["order"] == order
            assert a["question"] == row["question"] and a["packetSHA256"] == qc.digest(row["packet"].encode())
            assert a["promptSHA256"] == rec["inputSHA256"] == qc.digest(prompt(row).encode())
            assert a["model"] == rec["model"] == model and rec["reasoning"] == "medium"
            assert a["elapsedMs"] == sum(x["elapsedMs"] for x in rec["attempts"])
            assert rec["thread"] and rec["thread"] not in threads
            threads.add(rec["thread"])
            completed = []
            for att in rec["attempts"]:
                name = f"{order:03}/events-{att['n']}.jsonl"
                names.add(name)
                data = traces.read(name)
                assert qc.digest(data) == att["eventsSHA256"]
                events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
                qc.verify_events(events)
                done = [v for v in events if v["type"] == "turn.completed"]
                assert len(done) == att["completedTurns"]
                if done:
                    completed.append(events)
            (events,) = completed
            (thread,) = [e["thread_id"] for e in events if e["type"] == "thread.started"]
            (tokens,) = [e["usage"] for e in events if e["type"] == "turn.completed"]
            messages = [
                e["item"]["text"]
                for e in events
                if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
            ]
            assert a["status"] == "answered" and thread == rec["thread"]
            assert tokens == a["usage"] == rec["usage"] and rec["decision"] == json.loads(messages[-1])
            assert a["answer"] == rec["decision"]["answer"]
        assert names == set(traces.namelist())


def run(tier, verify):
    model = MODELS[tier]
    folder, work = RECORDS / tier, WORK / tier
    packets_path = RECORDS / "packets.json"
    rows = schedule(qc.load(packets_path), tier)
    plan = {
        "model": model,
        "reasoning": "medium",
        "instructions": INSTRUCTIONS,
        "conditionOrder": [{"id": r["id"], "arm": r["arm"]} for r in rows],
        "packetsSHA256": qc.digest(packets_path.read_bytes()),
        "scriptSHA256": qc.digest(Path(__file__).read_bytes()),
        "quotaGuardUsedPercent": runner.prior.USAGE_CEILING,
        "disabledTools": runner.DISABLED,
        "cliOptions": runner.OPTIONS,
    }
    plan = json.loads(qc.encode(plan))
    lock, path, archive = folder / "answer-plan.json", folder / "answers.json", folder / "answer-events.zip"
    if lock.exists() and qc.load(lock) != plan:
        raise ValueError("Stored model plan changed")
    if not verify:
        qc.check_login()
        qc.save(lock, plan)
        runner.MODEL = model
        (work / "neutral").mkdir(parents=True, exist_ok=True)
        answers = []
        for order, row in enumerate(rows, 1):
            session = work / "sessions" / f"{order:03}"
            text = prompt(row)
            if session.exists():
                rec = qc.load(session / "receipt.json")
            else:
                rec, _ = runner.call_model(work, session, text, runner.FINAL)
            if rec["inputSHA256"] != qc.digest(text.encode()) or rec["model"] != model:
                raise ValueError("Stored answer has different inputs")
            if rec.get("failure"):
                raise RuntimeError(
                    f"Model session {order} failed ({rec['failure']}); retain raw log for reconciliation"
                )
            answers.append(
                {
                    "id": row["id"],
                    "arm": row["arm"],
                    "order": order,
                    "question": row["question"],
                    "answer": rec["decision"]["answer"],
                    "status": "answered",
                    "model": model,
                    "elapsedMs": sum(att["elapsedMs"] for att in rec["attempts"]),
                    "usage": rec["usage"],
                    "packetSHA256": qc.digest(row["packet"].encode()),
                    "promptSHA256": rec["inputSHA256"],
                    "receipt": rec,
                }
            )
            qc.save(path, answers)
            print(f"{tier} {order}/{len(rows)}", flush=True)
        with ZipFile(archive.with_suffix(".partial"), "w", ZIP_DEFLATED) as out:
            for a in answers:
                for att in a["receipt"]["attempts"]:
                    name = f"{a['order']:03}/events-{att['n']}.jsonl"
                    out.write(work / "sessions" / name, name)
        archive.with_suffix(".partial").replace(archive)
    check_archive(archive, qc.load(path), rows, model)
    audit = {
        "model": model,
        "verifiedSessions": len(rows),
        "archiveSHA256": qc.digest(archive.read_bytes()),
        "answerRecordSHA256": qc.digest(path.read_bytes()),
        "planSHA256": qc.digest(lock.read_bytes()),
    }
    if verify:
        assert qc.load(folder / "answer-audit.json") == audit
    else:
        qc.save(folder / "answer-audit.json", audit)
    print(f"{tier}: {len(rows)} independent model sessions verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Offline replay, no model calls")
    args = parser.parse_args()
    for tier_name in MODELS:
        run(tier_name, args.verify)
    cohorts = [{a["receipt"]["thread"] for a in qc.load(RECORDS / t / "answers.json")} for t in MODELS]
    assert cohorts[0].isdisjoint(cohorts[1])
