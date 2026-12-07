"""Join predeclared address-only readers to the full original field and nearby passage baselines."""

from collections import defaultdict
from statistics import mean

from demo.library_transfer.eval import study, techqa_handoff, techqa_pointer_cost
from demo.library_transfer.eval import techqa_field_pairs as fields


def run():
    source = study.read(fields.OUT / "results.json")
    addresses = study.read(techqa_pointer_cost.OUT / "outcomes.json")
    lean = {(r["id"], r["arm"]): r for r in addresses["rows"]}
    all_arms = sorted(set(fields.ARMS) | set(techqa_pointer_cost.ARMS))
    grouped = defaultdict(list)
    for r in source["rows"]:
        result = dict(r["outcomes"])
        for arm in techqa_pointer_cost.ARMS:
            new = lean[r["id"], arm]
            if arm in result:
                assert result[arm]["complete"] == new["complete"] and result[arm]["tokens"] == new["tokens"]
            result[arm] = new
        for cohort in ("all", r["panel"], "active" if r["activated"] else "inactive"):
            grouped[cohort].append((r["id"], r["panel"], result))
    cohorts = []
    for cohort, rows in grouped.items():
        arms = {}
        for arm in all_arms:
            arms[arm] = dict(
                complete=sum(z[arm]["complete"] for _, _, z in rows),
                meanSourceTokens=mean(z[arm]["tokens"] for _, _, z in rows),
                startOfLinkedFieldComparedToThisArm=techqa_handoff.difference(
                    [(p, int(z["pairStart"]["complete"]) - int(z[arm]["complete"])) for _, p, z in rows]
                ),
                startOfNamedFieldComparedToThisArm=techqa_handoff.difference(
                    [(p, int(z["roleStart"]["complete"]) - int(z[arm]["complete"])) for _, p, z in rows]
                ),
            )
        cohorts.append(dict(cohort=cohort, n=len(rows), arms=arms))
    costs = [study.read(techqa_pointer_cost.OUT / f"{p}.json")["costs"] for p in "AB"]
    study.write_once(
        techqa_pointer_cost.OUT / "comparison.json",
        dict(
            evidence=study.filehash(fields.OUT / "results.json"),
            pointers=study.filehash(techqa_pointer_cost.OUT / "outcomes.json"),
            cohorts=cohorts,
            across144Notes={
                k: sum(r[k] for r in costs)
                for k in (
                    "sourcePointerJSONBytes",
                    "sourcePointerJSONGzipBytes",
                    "fieldIndexVectorsAvoided",
                    "fieldIndexVectorBytesAvoided",
                    "pointerBuildMS",
                )
            },
        ),
    )


if __name__ == "__main__":
    run()
