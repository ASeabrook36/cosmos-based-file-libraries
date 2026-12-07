"""Audit all successful and retained invalid native calls across the two paper panels."""

from collections import defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from .native import stage
from .selection import OUT


def main():
    totals = {}
    for name in "AB":
        root = study.root_for(stage(name))
        guard = study.read(root / "quota-guard.json")
        periods = defaultdict(list)
        for p in (root / "sessions").rglob("receipt.json"):
            periods[p.relative_to(root / "sessions").parts[0]].append(study.read(p))
        for p in (root / "incomplete-judge-returns").rglob("receipt.json"):
            periods["discarded malformed review"].append(study.read(p))
        phases = {}
        for k, rs in periods.items():
            phases[k] = dict(
                sessions=len(rs),
                attempts=sum(len(r["attempts"]) for r in rs),
                input=sum(r["usage"]["input_tokens"] for r in rs),
                cached=sum(r["usage"]["cached_input_tokens"] for r in rs),
                output=sum(r["usage"]["output_tokens"] for r in rs),
                totalSeconds=round(sum(v["elapsedMs"] for r in rs for v in r["attempts"]) / 1000, 2),
            )
        assert guard["guardObservations"] >= sum(v["attempts"] for v in phases.values())
        totals[name] = phases
    target = OUT / "results"
    study.write_once(target / "all-provider-cost.json", totals)
    body = [
        "# Complete included-quota trial accounting",
        "These counts include the preserved first review that mistyped one opaque case identifier. That entire "
        "four-card return was excluded from judging and retried under the identical frozen original blind prompt. "
        "Only the successful rerun contributed decisions. Every attempted provider call had an original recorded "
        "included-account guard check.",
        table(
            [
                "Panel",
                "Phase",
                "Sessions",
                "Attempts",
                "Input",
                "Cached within input",
                "Output",
                "Aggregate session seconds",
            ],
            [
                [
                    p,
                    key,
                    row["sessions"],
                    row["attempts"],
                    row["input"],
                    row["cached"],
                    row["output"],
                    row["totalSeconds"],
                ]
                for p, phase in totals.items()
                for key, row in phase.items()
            ],
        ),
    ]
    (target / "all-provider-cost.md").write_text("\n\n".join(body) + "\n")
    print([(k, sum(z["attempts"] for z in v.values())) for k, v in totals.items()])


if __name__ == "__main__":
    main()
