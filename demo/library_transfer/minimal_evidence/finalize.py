"""Project accepted, reviewed character intervals into a sealed key. All review outcomes remain recorded."""

import argparse
import copy
import json
from collections import Counter

from .prepare import FIXTURE, HERE, sha

ROOT = HERE.parents[2]
AUDIT = ROOT / "records/library-transfer-20261206/minimal-source-review"


def load(path):
    return json.loads(path.read_bytes())


def frozen_write(path, obj, verify):
    data = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode()
    if verify or path.exists():
        if path.read_bytes() != data:
            raise ValueError("Frozen file mismatch: " + str(path))
    else:
        path.write_bytes(data)
    return sha(data)


def variants(f):
    return [f["evidence"], *f.get("alternatives", [])]


def finalize(verify):
    original = load(FIXTURE / "gold.json")
    revised = load(HERE / "revision.json")
    assert sha((FIXTURE / "gold.json").read_bytes()) == load(FIXTURE / "lock.json")["files"]["gold.json"]
    verdicts = {}
    for filename in ["proposal", "revision"]:
        stage = load(AUDIT / (filename + "-review.json"))
        assert sha((HERE / (filename + ".json")).read_bytes()) == stage["proposalSHA256"]
        for batch in stage["reviews"]:
            for v in batch["decisions"]:
                verdicts[tuple(v["coordinate"])] = dict(
                    adequate=v["adequate"], reason=v["reason"], receipt=batch["receipt"]
                )
    decision_log = []
    rows = []
    counts = Counter()
    for oq, rq in zip(original, revised, strict=True):
        assert oq["id"] == rq["id"]
        qid = rq["id"]
        q = copy.deepcopy(rq)
        q_lines = {(e["document"], e["start_line"]) for f in oq["facts"] for group in variants(f) for e in group}
        for fi, (f, of) in enumerate(zip(q["facts"], oq["facts"], strict=True)):
            counts["facts"] += 1
            accepted = []
            strict = []
            for vi, group in enumerate(variants(f)):
                v = verdicts[qid, fi, vi]
                allowed_fact = {(e["document"], e["start_line"]) for e in variants(of)[vi]}
                used = {(e["document"], e["start_line"]) for e in group}
                assert used <= q_lines
                for e in group:
                    line = (FIXTURE / "corpus" / e["document"]).read_text().splitlines()[e["start_line"] - 1]
                    assert e["start_line"] == e["end_line"] and line[e["start_char"] : e["end_char"]] == e["quote"]
                    assert 0 <= e["start_char"] < e["end_char"] <= len(line)
                borrowed = sorted(used - allowed_fact)
                decision_log.append(dict(question=qid, fact=fi, alternative=vi, siblingFactCoordinates=borrowed, **v))
                if v["adequate"]:
                    if not borrowed:
                        strict.append(len(accepted))
                    accepted.append(group)
            f["status"] = "available" if accepted else "unavailable"
            f["evidence"] = accepted[0] if accepted else []
            f["alternatives"] = accepted[1:]
            f["acceptedChoicesWithoutSiblingCoordinates"] = strict
            counts["availableFacts"] += bool(accepted)
            counts["strictFactOnlyAvailable"] += bool(strict)
            counts["acceptedChoices"] += len(accepted)
        counts["questions"] += 1
        counts["allFactsAvailableQuestions"] += all(f["status"] == "available" for f in q["facts"])
        counts["allFactsStrictlyAvailableQuestions"] += all(
            f["acceptedChoicesWithoutSiblingCoordinates"] for f in q["facts"]
        )
        rows.append(q)
    assert len(decision_log) == 61 and counts["facts"] == 52 and counts["questions"] == 36
    strict_rows = copy.deepcopy(rows)
    for q in strict_rows:
        for f in q["facts"]:
            choices = variants(f)
            approved = [choices[i] for i in f["acceptedChoicesWithoutSiblingCoordinates"]]
            f["status"] = "available" if approved else "unavailable"
            f["evidence"] = approved[0] if approved else []
            f["alternatives"] = approved[1:]
            f["acceptedChoicesWithoutSiblingCoordinates"] = list(range(len(approved)))
    key_sha = frozen_write(HERE / "gold.json", strict_rows, verify)
    composite_sha = frozen_write(HERE / "question-composite.json", rows, verify)
    decisions_sha = frozen_write(HERE / "decisions.json", decision_log, verify)
    components = {
        p.name: sha(p.read_bytes())
        for p in [
            HERE / "prepare.py",
            HERE / "review.py",
            HERE / "revise.py",
            HERE / "finalize.py",
            HERE / "exposure.py",
            HERE / "selections.txt",
            HERE / "proposal.json",
            HERE / "revision.json",
            AUDIT / "proposal-review.json",
            AUDIT / "revision-review.json",
        ]
    }
    frozen_write(
        HERE / "lock.json",
        dict(
            keySHA256=key_sha,
            compositeKeySHA256=composite_sha,
            decisionSHA256=decisions_sha,
            originalFixtureSHA256=load(FIXTURE / "lock.json")["sha256"],
            components=components,
            counts=dict(counts),
        ),
        verify,
    )
    print(key_sha, dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    finalize(parser.parse_args().verify)
