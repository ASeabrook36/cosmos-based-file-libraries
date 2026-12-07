"""Score paired answers with references opened to original lines and the condition hidden."""

import argparse
import hashlib
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.frozen_transfer import grade as prior  # noqa: E402
from demo.row_header_trial import prepare, run_answers  # noqa: E402

RECORD = prepare.RECORD
RULES = (
    prior.RULES
    + """
A single citation may point to two disjoint original lines. All citation text presented here has
already been resolved where possible. Evaluate the exact source locations identified, wherever they came from.
Ignore the spelling and formatting of references. Column headings that include a unit can establish it for
a cited row. Where table conventions, notes or captions are essential to the claim, require them too.
For absence, accept a properly qualified answer justified by the cited column inventory or explicit source
statement. Do not demand proof that a field is absent from every other source.
An unresolved citation supplies no evidence.
"""
)
# A valid issued identifier may appear bare, in brackets, or alongside other identifiers.
TOKEN = re.compile(r"(?<![\w-])row-[A-Za-z0-9]+-\d+(?![\w-])")
MODEL = "gpt-6.2-sol"


def load_cases():
    packets = {(p["id"], p["arm"]): p for p in prepare.read(RECORD / "packets.json")}
    truth = {q["id"]: q for path in (prepare.HERE / "fixture").glob("*/gold.json") for q in prepare.read(path)}
    cases, groups, lookup = {}, defaultdict(set), {}
    for tier in run_answers.MODELS:
        answers = prepare.read(RECORD / tier / "answers.json")
        assert len(answers) == len(packets)
        for a in answers:
            qid, arm = a["id"], a["arm"]
            p = packets[qid, arm]
            assert a["packetSHA256"] == prepare.sha(p["packet"].encode()) and a["status"] == "answered"
            known = p["resolutions"]
            used = TOKEN.findall(a["answer"])
            text = TOKEN.sub(lambda m, index=known: ", ".join(index.get(m[0], ["unresolved citation"])), a["answer"])
            docs = []
            for s in p["sources"]:
                lines = s["text"].splitlines()
                assert len(lines) == s["end_line"] - s["start_line"] + 1
                docs.append(
                    dict(
                        document=s["document"],
                        section=s["heading_path"],
                        lines="\n".join(f"L{n} {v}" for n, v in enumerate(lines, s["start_line"])),
                    )
                )
            key = truth[qid]
            payload = dict(
                question=p["question"],
                referenceAnswer=key["answer"],
                facts=[f["text"] for f in key["facts"]],
                delivered=docs,
                additionalDeliveredMetadata=p["metadata"],
                candidateAnswer=text,
            )
            uid = prior.idhash(payload)[:16]
            case = dict(caseId=uid, **payload)
            assert uid not in cases or cases[uid] == case
            cases[uid] = case
            groups[qid].add(uid)
            lookup[tier, qid, arm] = (uid, used, [v for v in used if v not in known])
    return cases, groups, lookup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    parser.add_argument("--work", type=Path, default=Path("/private/tmp/fli-row-header-review-20261206"))
    args = parser.parse_args()
    target = RECORD / "reviews.json"
    cases, groups, lookup = load_cases()
    if args.run:
        prior.live.qc.check_login()
        (args.work / "neutral").mkdir(parents=True, exist_ok=True)
    replay = {} if args.run else {tuple([r["role"], *r["ids"]]): r["receipt"] for r in prepare.read(target)["reviews"]}
    receipts, grades = [], defaultdict(list)

    def review(job):
        role, ids = job
        prompt = prior.ROLES[role] + "\n" + RULES + "\n" + prior.live.qc.encode([cases[uid] for uid in ids])
        if args.run:
            folder = args.work / f"r{role + 1}-{prior.idhash(ids)[:12]}"
            if not (folder / "receipt.json").exists():
                prior.live.call_model(args.work, folder, prompt, prior.SCHEMA, model=MODEL)
            rec = prepare.read(folder / "receipt.json")
            assert (folder / "input.txt").read_text() == prompt
            for a in rec["attempts"]:
                events = folder / f"events-{a['n']}.jsonl"
                assert prepare.sha(events.read_bytes()) == a["eventsSHA256"]
                prior.live.events(events)
        else:
            rec = replay[role, *ids]
        assert rec["inputSHA256"] == hashlib.sha256(prompt.encode()).hexdigest() and rec["model"] == MODEL
        assert rec["schemaSHA256"] == prior.live.digest_obj(prior.SCHEMA)
        decisions = rec["decision"]["cases"]
        assert sorted(d["caseId"] for d in decisions) == sorted(ids)
        for d in decisions:
            assert len(d["facts"]) == len(cases[d["caseId"]]["facts"])
            assert all(not f["supported"] or f["correct"] for f in d["facts"])
        return dict(role=role, ids=ids, receipt=rec)

    for role in range(3):
        selected = set(cases) if role < 2 else {k for k, v in grades.items() if prior.flags(v[0]) != prior.flags(v[1])}
        print(f"Reviewer {role + 1}: {len(selected)} cases", flush=True)
        tasks = [(role, b) for b in prior.batches(groups, role, selected)]
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            for r in executor.map(review, tasks):
                receipts.append(r)
                for d in r["receipt"]["decision"]["cases"]:
                    grades[d["caseId"]].append(d)
    assert len({r["receipt"]["thread"] for r in receipts}) == len(receipts)
    rows = []
    for (tier, qid, arm), (uid, used, invalid) in sorted(lookup.items()):
        ds = grades[uid]
        d = ds[-1]
        correct = all(f["correct"] for f in d["facts"]) and not d["extraWrong"]
        supported = correct and all(f["supported"] for f in d["facts"]) and not d["extraUnsupported"]
        rows.append(
            dict(
                tier=tier,
                id=qid,
                arm=arm,
                caseId=uid,
                correct=correct,
                supported=supported,
                adjudicated=len(ds) == 3,
                used=used,
                unresolved=invalid,
                judgment=d,
            )
        )
    result = dict(gradeRules=RULES, model=MODEL, distinctCases=len(cases), reviews=receipts, rows=rows)
    if args.run:
        prepare.save(target, result)
    else:
        assert result == prepare.read(target)
    for tier in run_answers.MODELS:
        for arm in run_answers.ARMS:
            matched = [r for r in rows if r["tier"] == tier and r["arm"] == arm]
            print(
                tier,
                arm,
                "correct",
                sum(r["correct"] for r in matched),
                "supported",
                sum(r["supported"] for r in matched),
                "of",
                len(matched),
            )


if __name__ == "__main__":
    main()
