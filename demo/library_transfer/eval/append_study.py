"""Run and replay source-superset trials, sharing an answer only at an exact native input digest."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import study


def verify_lineage(stage, answer, prompt):
    """Follow parent reuse to the original physical session and validate the complete native event archive."""
    while answer.get("reusedFrom"):
        stage = answer["reusedFrom"]
        upstream = study.read(study.root_for(stage) / "answers.json")
        options = [
            r
            for r in upstream
            if r["thread"] == answer["thread"]
            and r["tier"] == answer["tier"]
            and r["id"] == answer["id"]
            and r["promptSHA256"] == answer["promptSHA256"]
        ]
        assert options
        answer = options[0]
    with study.context(study.root_for(stage), stage):
        receipt = study.native.session(
            answer["receipt"], prompt, study.native.live.FINAL, study.native.MODELS[answer["tier"]], False
        )
    assert (
        receipt["thread"] == answer["thread"]
        and receipt["decision"]["answer"] == answer["answer"]
        and receipt["usage"] == answer["usage"]
    )


def answers(stage, live, workers):
    out = study.root_for(stage)
    design, qs = study.verify_seal(out)
    parent = design["reusedStage"]
    study.verify_seal(study.root_for(parent))
    shared = defaultdict(dict)
    for a in study.read(study.root_for(parent) / "answers.json"):
        shared[a["tier"], a["id"], a["promptSHA256"]][a["arm"]] = a
    if live:
        study.native.preflight()

    def run(job):
        qid, tier = job["id"], job["tier"]
        row = qs[qid]
        prompts = {a: study.native.prompt(row["question"], row[a]["text"]) for a in design["arms"]}
        digests = {a: study.qc.digest(p.encode()) for a, p in prompts.items()}
        local = {}
        results = []
        for pos, a in enumerate(job["arms"], 1):
            digest = digests[a]
            parent_options = shared.get((tier, qid, digest), {})
            seed = a.removesuffix("_append")
            if parent_options:
                original = (
                    parent_options.get(a) or parent_options.get(seed) or parent_options[sorted(parent_options)[0]]
                )
                ref = {**original, "reusedFrom": parent, "sameInputAs": original["arm"]}
            else:
                aliases = [v for v in design["arms"] if digests[v] == digest]
                rep = seed if seed in aliases else min(aliases, key=lambda s: (s.endswith("_append"), s))
                if rep not in local:
                    path = f"answer/{tier}/{qid}-{rep}"
                    rec = study.native.session(
                        path, prompts[a], study.native.live.FINAL, study.native.MODELS[tier], live
                    )
                    local[rep] = dict(
                        id=qid,
                        tier=tier,
                        receipt=path,
                        thread=rec["thread"],
                        answer=rec["decision"]["answer"],
                        elapsedMs=sum(it["elapsedMs"] for it in rec["attempts"]),
                        usage=rec["usage"],
                        reusedFrom=None,
                        promptSHA256=digest,
                    )
                ref = {**local[rep], "sameInputAs": rep if a != rep else None}
            results.append({**ref, "arm": a, "orderInGroup": pos})
        if live:
            print(tier, qid, "answered", flush=True)
        return results

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [a for group in pool.map(run, design["schedule"]) for a in group]
    owners = defaultdict(set)
    for a in rows:
        owners[a["thread"]].add((a["tier"], a["id"], a["promptSHA256"]))
    assert len(rows) == len(qs) * 2 * 4 and all(len(x) == 1 for x in owners.values())
    if live:
        study.write_once(out / "answers.json", rows)
    else:
        assert rows == study.read(out / "answers.json")
        verified = set()
        for a in rows:
            if a["thread"] in verified or not a["reusedFrom"]:
                continue
            q = qs[a["id"]]
            verify_lineage(stage, a, study.native.prompt(q["question"], q[a["arm"]]["text"]))
            verified.add(a["thread"])
    print("Verified", len(rows), "logical answers and", len(owners), "distinct native threads", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("answer", "verify-answers", "grade", "verify-grades"))
    p.add_argument("--stage", required=True, choices=("append-unscoped", "append-external-c-scoped"))
    p.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    a = p.parse_args()
    with study.context(study.root_for(a.stage), a.stage):
        if a.action.endswith("answers") or a.action == "answer":
            answers(a.stage, a.action == "answer", a.workers)
        else:
            study.grades(study.root_for(a.stage), a.action == "grade", a.workers)
