"""Ask blinded reviewers which original rubric facts are necessary for a direct answer."""

import argparse
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from evidence_audit import BASE, digest, load, save

sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from quota_cli import check_login, completion, encode, field_schema  # noqa: E402
from run_source_context import ContextPilot  # noqa: E402

BOOL = {"type": "boolean"}
STR = {"type": "string"}
SCHEMA = field_schema(
    {"items": {"type": "array", "items": field_schema({"id": STR, "necessary": BOOL, "reason": STR})}}
)
STANDARD = (
    "Decide from the wording of the question and each expected fact alone whether an accurate, responsive, "
    "self-contained answer must communicate the substance of that fact. Mark necessary for each explicitly "
    "requested result, mandatory condition, qualification, or reasoning without which the answer would be "
    "misleading. Mark unnecessary only when it is solely background, such as restating a premise the question "
    "already gives, and the entire user request can be accurately satisfied while omitting it. Do not discard "
    "an exception, safety condition, second date, accountable actor or required step simply because it seems "
    "obvious. Explanations can be expressed differently than the key. A question with only one expected fact "
    "requires that fact. For each claim ID return one decision and concise reasoning. Use no other materials.\n"
)
PROMPTS = (
    "Independently assess what a rulebook user actually asked to learn.",
    "Independently check the minimum complete answer to each question, preserving every requested result.",
)


def source():
    return [
        {"question": q["question"], "claims": [{"id": c["id"], "fact": c["fact"]} for c in q["claims"]]}
        for q in load(BASE / "gold-references.json")
    ]


def classify(args):
    check_login()
    client = object.__new__(ContextPilot)
    client.until = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)
    client.quota_state = args.quota_state
    client.work = args.audit
    cases = source()

    def one(pair):
        i, intro = pair
        data = cases[:]
        random.Random(20261203 + i).shuffle(data)
        client.guard()
        grade, rcpt = completion(
            intro + "\n" + STANDARD + encode(data), SCHEMA, args.audit / f"judge-{i}", args.audit / "neutral"
        )
        expected = {c["id"] for q in cases for c in q["claims"]}
        assert len(grade["items"]) == len(expected) and {c["id"] for c in grade["items"]} == expected
        return grade["items"], {
            k: rcpt[k] for k in ("model", "inputHash", "outputHash", "eventsHash", "usage", "attempt")
        }

    client.guard(force=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(one, enumerate(PROMPTS, 1)))
    client.guard(force=True)
    rows = {
        k["id"]: [next(r for r in result if r["id"] == k["id"]) for result, _ in results]
        for q in cases
        for k in q["claims"]
    }
    retained = {id_: any(v["necessary"] for v in reviews) for id_, reviews in rows.items()}
    assert all(any(retained[c["id"]] for c in q["claims"]) for q in cases)
    save(
        args.audit / "classification.json",
        {
            "retained": retained,
            "decisions": rows,
            "receipts": [r for _, r in results],
            "rubricSHA256": digest((BASE / "gold-references.json").read_bytes()),
        },
    )


def publish(args):
    decisions = load(args.audit / "classification.json")
    retained = decisions["retained"]
    agg = defaultdict(Counter)
    changes = []
    for f in args.scorecards:
        card = load(f)
        for r in card["trials"]:
            kept = [c for c in r["claims"] if retained[c["id"]]]
            material = r["materialExtra"] or bool(r["invalidCitations"])
            assert r["pass"] == (not material and all(c["correct"] and c["supported"] for c in r["claims"]))
            adjusted = not material and all(c["correct"] and c["supported"] for c in kept)
            v = agg[r["model"] + "/" + r["arm"]]
            v["trials"] += 1
            v["primary"] += r["pass"]
            v["onlyUnanimousRequiredOrDisputed"] += adjusted
            if adjusted != r["pass"]:
                changes.append({"model": r["model"], "arm": r["arm"], "id": r["id"], "repeat": r["repeat"]})
    save(
        args.output,
        {
            "method": "Post-hoc content sensitivity motivated by a W15 failure. Two independent tool-"
            "disabled reviewers saw only shuffled questions and expected facts. Both had to independently consider "
            "a fact unnecessary to omit it. All original factual and support rulings, extra-assertion penalties and "
            "citation checks remain fixed. This diagnostic is secondary; it cannot replace the prospective rubric.",
            "sourceScorecardsSHA256": [digest(f.read_bytes()) for f in args.scorecards],
            "decisions": decisions,
            "omittedOnlyWhenUnanimous": [k for k, v in retained.items() if not v],
            "byArm": dict(agg),
            "changed": changes,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["classify", "publish"])
    p.add_argument("--audit", type=Path, required=True)
    p.add_argument("--quota-state", type=Path)
    p.add_argument("--scorecards", type=Path, nargs="+")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    (classify if args.stage == "classify" else publish)(args)
