"""Two blind source examiners diagnose where fully supported answers were lost."""

import argparse
import hashlib
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

HERE = Path(__file__).resolve().parent
ARMS = ("flat", "nearby", "structure")
STAGES = ("primary", "unscoped", "external-b-scoped", "external-c-scoped")
STR = {"type": "string"}
B = {"type": "boolean"}
FACT = {
    "type": "object",
    "properties": {"sufficient": B, "quotes": {"type": "array", "items": STR}, "reason": STR},
    "required": ["sufficient", "quotes", "reason"],
    "additionalProperties": False,
}
CASE = {
    "type": "object",
    "properties": {"id": STR, "facts": {"type": "array", "items": FACT}},
    "required": ["id", "facts"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"cases": {"type": "array", "items": CASE}},
    "required": ["cases"],
    "additionalProperties": False,
}
BASE = """Independently assess whether a reader could give a fully supported answer using only the supplied visible source
packet. Each case is independent. You are examining the available source, not answering the question or grading a person's answer.
For each material fact requested, provide a short quote or several verbatim quotes jointly establishing the answer,
its scope, date, subject and comparisons where necessary. Values pasted from a reference answer are not source evidence.
An alternate correct interpretation or applicable example supported by the packet is sufficient. If a reference asks for
irrelevant detail, measure what the question actually requires. If a required fact is missing say specifically what is
missing, and mark insufficient. Copy each quote exactly from the visible source text. For intentionally unanswerable
questions an appropriate conclusion about insufficient supplied evidence can be supported without a quotation. Do not
infer absence from a whole library. Return exactly one decision per required fact, in the supplied order."""
SECOND = """A preceding source examiner's tentative decisions are included. Independently verify each against the ENTIRE
visible packet. Reject evidence that fails to establish the requested name, comparison, conditions or provenance.
Search for alternate visible evidence before accepting a declaration of insufficiency. Return your own complete proof."""


def sig(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def select():
    seen = {}
    maprows = []
    for stage in STAGES:
        root = study.root_for(stage)
        design, packets = study.verify_seal(root)
        gold = {q["id"]: q for q in study.read(study.ROOT / design["fixture"] / "gold.json")}
        grouped = defaultdict(list)
        for q in gold.values():
            grouped[q["genre"]].append(q)
        for genre, questions in sorted(grouped.items()):
            for q in sorted(questions, key=lambda q: sig(["library-sufficiency-v1", stage, q["id"]]))[:2]:
                for arm in ARMS:
                    payload = dict(
                        question=q["question"],
                        reference=q["answer"],
                        facts=[f["text"] for f in q["facts"]],
                        evidence=packets[q["id"]][arm]["text"],
                    )
                    ident = sig(payload)[:18]
                    seen[ident] = payload
                    maprows.append(dict(stage=stage, id=q["id"], genre=genre, arm=arm, case=ident))
    return seen, maprows


def batches(rows, source):
    available = list(rows)
    while available:
        batch = []
        used = set()
        later = []
        for i in available:
            query = source[i]["question"]
            if len(batch) < 3 and query not in used:
                batch.append(i)
                used.add(query)
            else:
                later.append(i)
        yield batch
        available = later


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--verify", action="store_true")
    a.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = a.parse_args()
    out = study.RECORDS / "source-sufficiency"
    out.mkdir(exist_ok=True)
    cases, links = select()
    design = dict(
        protocol=study.filehash(HERE / "protocol.md"),
        implementation=study.filehash(Path(__file__)),
        link=links,
        inputHashes={i: sig(c) for i, c in cases.items()},
    )
    study.write_once(out / "design.json", design)
    work = Path("/private/tmp/fli-library-transfer-source-sufficiency-20261206")
    with patch.multiple(study.native, OUT=out, WORK=work):
        if not args.verify:
            study.native.preflight()
        previous = {}
        for role in (1, 2):

            def do(ids):
                cards = [{"id": i, **cases[i], **({"proposed": previous[i]} if previous else {})} for i in ids]
                prompt = BASE + "\n" + (SECOND if role == 2 else "") + "\n" + json.dumps(cards, ensure_ascii=False)
                rec = study.native.session(
                    "review/r" + str(role) + "-" + sig(ids)[:16], prompt, SCHEMA, study.JUDGE, not args.verify
                )
                answers = {r["id"]: r["facts"] for r in rec["decision"]["cases"]}
                if set(answers) != set(ids):
                    raise ValueError("Missing blind case")
                result = []
                for i, facts in answers.items():
                    if len(facts) != len(cases[i]["facts"]):
                        raise ValueError("Missing fact")
                    packet = " ".join(cases[i]["evidence"].split())
                    checks = []
                    for f in facts:
                        matching = all(" ".join(q.split()) in packet for q in f["quotes"])
                        checks.append(
                            {
                                **f,
                                "quotesVerified": matching,
                                "eligibleProof": bool(f["sufficient"] and f["quotes"] and matching),
                            }
                        )
                    result.append((i, checks))
                return result

            ordered = sorted(cases, key=lambda x: sig([role, x]))
            with ThreadPoolExecutor(args.workers) as ex:
                values = dict(pair for group in ex.map(do, batches(ordered, cases)) for pair in group)
            study.write_once(out / f"examiner-{role}.json", values)
            previous = values


if __name__ == "__main__":
    main()
