"""Replay the frozen standalone jobs' completed receipts at the bulk guard, without calling any model."""

from collections import Counter, defaultdict

from . import study


def audit(stage):
    out = study.root_for(stage)
    target = out / "bulk-ceiling-checkpoint.json"
    if target.is_file():
        return study.read(target)
    d, packets = study.verify_seal(out)
    snapshots = {
        str(p.parent.relative_to(out / "sessions")): study.filehash(p) for p in (out / "sessions").rglob("receipt.json")
    }
    checks = []
    with study.context(out, stage):

        def check(folder, prompt, schema, model):
            if folder in snapshots:
                receipt = study.native.session(folder, prompt, schema, model, False)
                checks.append({"folder": folder, "receiptSHA256": snapshots[folder], "thread": receipt["thread"]})

        for job in d["schedule"]:
            tier, q = job["tier"], job["id"]
            for arm in job["arms"]:
                prompt = study.native.prompt(packets[q]["question"], packets[q][arm]["text"])
                check(f"answer/{tier}/{q}-{arm}", prompt, study.native.live.FINAL, study.native.MODELS[tier])
        if any(v.startswith("review/") for v in snapshots):
            gold = {r["id"]: r for r in study.read(study.ROOT / d["fixture"] / "gold.json")}
            groups = defaultdict(set)
            cases = {}
            for a in study.read(out / "answers.json"):
                q = gold[a["id"]]
                material = packets[a["id"]][a["arm"]]["text"]
                payload = dict(
                    question=q["question"],
                    referenceAnswer=q["answer"],
                    facts=[f["text"] for f in q["facts"]],
                    evidence=material,
                    candidateAnswer=a["answer"],
                )
                key = study.common.idhash(payload)[:16]
                groups[a["id"]].add(key)
                cases[key] = dict(caseId=key, **payload)
            for role in (0, 1):
                for ids in study.common.batches(groups, role, set(cases)):
                    folder = f"review/r{role + 1}-{study.common.idhash(ids)[:12]}"
                    prompt = (
                        study.common.ROLES[role] + "\n" + study.RULES + "\n" + study.qc.encode([cases[i] for i in ids])
                    )
                    check(folder, prompt, study.common.SCHEMA, study.JUDGE)
        assert len(checks) == len(snapshots) == len({r["thread"] for r in checks})
        physical = study.native.WORK / "sessions"
        for p in physical.rglob("events-*.jsonl"):
            if not (p.parent / "receipt.json").is_file():
                assert not any(e["type"] == "turn.completed" for e in study.native.live.events(p)), p
        last = max((study.native.WORK / "meter").glob("*.json"))
        result = {
            "stage": stage,
            "freezeSHA256": study.filehash(out / "freeze.json"),
            "scope": "At the 90 percent bulk guard, all archived completed event streams were checked "
            "against the original source, prompt, model, schema and usage. No outcome selection was performed.",
            "counts": dict(Counter(v["folder"].split("/")[0] for v in checks)),
            "lastAdmittedAccountMeter": study.read(last),
            "receipts": sorted(checks, key=lambda x: x["folder"]),
        }
        study.write_once(target, result)
        print(stage, result["counts"], flush=True)
        return result


if __name__ == "__main__":
    for name in ("menu-core-u1", "raw-u2"):
        audit(name)
