"""Display the original and independent experiments separately, with a descriptive cross-domain aggregate."""

from collections import defaultdict

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import bank

ORIGINAL = study.root_for("capability-menu-independent") / "results-5-arms.json"
THRESHOLD = (
    "Descriptive only. Separate original/replication first; no pooled promotion or retrospective reader selection."
)


def seal():
    study.write_once(
        bank.MAIN / "transfer-plan.json",
        dict(
            prior=study.filehash(ORIGINAL),
            newFreeze=study.filehash(bank.MAIN / "freeze.json"),
            groups=["original", "replication", "all", "section available", "table available", "nearby only"],
            counts="Fully supported, paired wins/losses, per-model, per-family and 95% source-cluster intervals.",
            status=THRESHOLD,
        ),
    )


def summarize():
    seal()
    arms = ("verified", "static")
    old = study.read(ORIGINAL)["rows"]
    new = study.read(bank.MAIN / "replication-results.json")["rows"]
    raw = [{**v, "study": tag} for tag, rr in (("original", old), ("replication", new)) for v in rr if v["arm"] in arms]
    source = {r["id"]: r["document"] for r in raw}
    assert len(source) == 64 and len(set(source.values())) == 64 and len(raw) == 64 * 4
    groups = {
        **{k: [r for r in raw if r["study"] == k] for k in ("original", "replication")},
        "all": raw,
        "section available": [r for r in raw if "section" in r["availableKinds"]],
        "table available": [r for r in raw if "table" in r["availableKinds"]],
        "nearby only": [r for r in raw if r["availableKinds"] == ["nearby"]],
        **{f: [r for r in raw if r["genre"] == f] for f in sorted({r["genre"] for r in raw})},
    }
    summary = {}
    for name, rs in groups.items():
        by_tier = {}
        for tier in ("both", *study.native.MODELS):
            pairs = defaultdict(dict)
            for r in rs:
                if tier == "both" or tier == r["tier"]:
                    pairs[r["tier"], r["id"]][r["arm"]] = r
            assert all(set(p) == set(arms) for p in pairs.values())
            by_tier[tier] = dict(
                paired=analysis.paired(pairs, "static", "verified", source),
                n=len(pairs),
                **{arm: sum(p[arm]["supported"] for p in pairs.values()) for arm in arms},
            )
        summary[name] = by_tier
    return summary


def main():
    summary = summarize()
    study.write_once(bank.MAIN / "cross-study-descriptive.json", summary)
    body = [
        "# Does a verified reading menu transfer to a second set of source families?",
        "The original 24-source experiment suggested the replication. The separate 40-source "
        "replication is the independent test. "
        "The pooled estimate describes this particular six-family mix and includes the first "
        "exploratory result. It cannot independently confirm it. "
        "Both comparisons use the same static and verified tool implementations. Section and table "
        "availability can overlap. "
        "The ordinary, single-response controls are reported in the independent primary result.",
        table(
            ["Cohort", "Source files", "Static support", "Verified support", "Wins / losses", "Difference [95%], pp"],
            [
                [
                    s,
                    v["paired"]["clusters"],
                    f"{v['static']} / {v['n']}",
                    f"{v['verified']} / {v['n']}",
                    f"{v['paired']['wins']} / {v['paired']['losses']}",
                    f"{v['paired']['gainPP']} {v['paired']['pairedClusterBootstrap95PP']}",
                ]
                for s, m in summary.items()
                for v in [m["both"]]
            ],
        ),
    ]
    (bank.MAIN / "cross-study-descriptive.md").write_text("\n\n".join(body) + "\n")


if __name__ == "__main__":
    import sys

    seal() if "--plan" in sys.argv else main()
