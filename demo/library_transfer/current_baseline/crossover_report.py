"""Compare prespecified parameter rules with fixed targets across the same questions and budgets."""

import gzip
import json
from collections import Counter
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEO
from demo.library_transfer.geometry.join import intervals
from demo.library_transfer.geometry.report import table

from .crossover import CAPS, ROOT, TARGETS
from .sizes import REGISTRY


def run():
    sample_rows = study.read(GEO / "rows.json")
    files = study.read(GEO / "panel-files.json")
    groups = {}

    def find(x):
        if x not in groups:
            groups[x] = x
        while groups[x] != x:
            groups[x] = groups[groups[x]]
            x = groups[x]
        return x

    relevant = {p for p, _ in REGISTRY.values()}
    for r in sample_rows:
        p = r["panel"]
        if p in relevant:
            for f in r["clusters"]:
                a, b = find(p + r["id"]), find(files[p][f])
                groups[max(a, b)] = min(a, b)
    rows = []
    cells = []
    for tag, (panel, _) in REGISTRY.items():
        path = ROOT / tag
        lock = study.read(path / "receipt-lock.json")
        assert (
            study.filehash(path / "receipts.json.gz") == lock["receipts"]
            and study.filehash(path / "orders.json.gz") == lock["orders"]
        )
        for r in json.loads(gzip.decompress((path / "receipts.json.gz").read_bytes())):
            rows.append({**r, "panel": panel, "tag": tag, "cluster": find(panel + r["id"])})
    cohorts = {**{n: [n] for n in REGISTRY}, "all": list(REGISTRY), "standalone": ["u1", "u2"]}
    rules = []
    morphology = []
    lookup = {(r["tag"], r["id"], r["cap"], r["arm"]): r for r in rows}
    cfg = study.read(ROOT / "lock.json")
    for cohort, members in cohorts.items():
        rr = [z for z in rows if z["tag"] in members]
        ids = sorted({(z["tag"], z["id"]) for z in rr})
        for variant in ["", "Nearby"]:
            for cap, closest, fits in zip(CAPS, cfg["nearHalf"], cfg["twoFit"], strict=True):
                inputs = [z for z in rr if z["cap"] == cap]
                current = [f"v{t}" + variant for t in TARGETS]
                if variant:
                    current += ["leading425Serve", "centered425Serve"]
                c = {a: sum(z["complete"] is True for z in inputs if z["arm"] == a) for a in current}
                keyed = sum(z["complete"] is not None for z in inputs if z["arm"] == current[0])
                best = max(c[a] for a in current[:3])
                cells.append(
                    dict(
                        cohort=cohort,
                        variant=variant or "Ranked",
                        cap=cap,
                        all=len(ids),
                        keyed=keyed,
                        counts=c,
                        bestFixed=[a for a in current[:3] if c[a] == best],
                        closest=f"v{closest}" + variant,
                        twoFit=f"v{fits}" + variant,
                    )
                )
        for variant in ["", "Nearby"]:
            for rule, choice in [("nearestHalf", cfg["nearHalf"]), ("twoFit", cfg["twoFit"])]:
                for fixed in TARGETS:
                    cs = Counter()
                    paired = []
                    for tag, q in ids:
                        deltas = []
                        for cap, n in zip(CAPS, choice, strict=True):
                            a = lookup[tag, q, cap, f"v{n}" + variant]
                            b = lookup[tag, q, cap, f"v{fixed}" + variant]
                            if a["complete"] is None:
                                continue
                            delta = int(a["complete"]) - int(b["complete"])
                            cs[delta] += 1
                            deltas.append(delta)
                        if deltas:
                            paired.append(dict(delta=mean(deltas), cluster=a["cluster"]))
                    rules.append(
                        dict(
                            cohort=cohort,
                            variant=variant or "Ranked",
                            rule=rule,
                            fixed=fixed,
                            distinctKeyedQuestions=len(paired),
                            wins=cs[1],
                            losses=cs[-1],
                            deltaPP=round(mean(r["delta"] for r in paired) * 100, 2),
                            sourceClusterInterval=intervals(paired),
                        )
                    )
        for cap in CAPS:
            for arm, vs in [
                ("centered425Serve", "leading425Serve"),
                ("centered425Serve", "v425Nearby"),
                ("centered425Serve", "v500Nearby"),
                ("leading425Serve", "v500Nearby"),
            ]:
                paired = []
                for tag, q in ids:
                    a = lookup[tag, q, cap, arm]
                    b = lookup[tag, q, cap, vs]
                    if a["complete"] is not None:
                        paired.append(
                            dict(
                                delta=int(a["complete"]) - int(b["complete"]),
                                cluster=a["cluster"],
                                tokenDelta=a["tokens"] - b["tokens"],
                            )
                        )
                morphology.append(
                    dict(
                        cohort=cohort,
                        cap=cap,
                        arm=arm,
                        baseline=vs,
                        n=len(paired),
                        wins=sum(z["delta"] == 1 for z in paired),
                        losses=sum(z["delta"] == -1 for z in paired),
                        interval=intervals(paired),
                        meanTokenChange=round(mean(z["tokenDelta"] for z in paired), 1),
                    )
                )
    study.write_once(ROOT / "summary.json", dict(cells=cells, rules=rules, serving=morphology))
    text = [
        "# Does the best chunk size follow the reader's token allowance?",
        (
            "Each cap uses exactly the same per-question index ranks. The table counts complete known "
            "evidence across 205 source-scorable questions. The six original samples retain 230 total "
            "questions. No model answers are included in this comparison."
        ),
    ]
    heading = [
        "Cohort",
        "Cap",
        "Scorable/all",
        "Ranked 190",
        "Ranked 425",
        "Ranked 500",
        "Adjacent 190",
        "Adjacent 425",
        "Adjacent 500",
        "Leading crop",
        "Query-centered crop",
    ]
    selected = []
    for cohort in ["all", "standalone", *REGISTRY]:
        for cap in CAPS:
            rank, adj = [
                next(z for z in cells if z["cohort"] == cohort and z["cap"] == cap and z["variant"] == v)
                for v in ["Ranked", "Nearby"]
            ]
            selected.append(
                [
                    cohort,
                    cap,
                    f"{adj['keyed']}/{adj['all']}",
                    *[rank["counts"][f"v{t}"] for t in TARGETS],
                    *[adj["counts"][f"v{t}Nearby"] for t in TARGETS],
                    adj["counts"]["leading425Serve"],
                    adj["counts"]["centered425Serve"],
                ]
            )
    text.extend(
        [
            table(heading, selected),
            "## Prespecified rules versus a fixed target",
            (
                "These comparisons weight the five budgets equally for each question and resample connected "
                "source documents. The same question seen at five budgets remains one observation in the "
                "interval."
            ),
            table(
                [
                    "Cohort",
                    "Mode",
                    "Rule",
                    "Fixed target",
                    "Questions",
                    "Wins/losses across budgets",
                    "Net pp",
                    "95% source-cluster interval",
                ],
                [
                    [
                        z["cohort"],
                        z["variant"],
                        z["rule"],
                        z["fixed"],
                        z["distinctKeyedQuestions"],
                        f"{z['wins']}/{z['losses']}",
                        z["deltaPP"],
                        z["sourceClusterInterval"],
                    ]
                    for z in rules
                    if z["cohort"] in ("all", "standalone")
                ],
            ),
            "## Serving the existing 500-token index",
            (
                "A leading or query-centered crop returns up to 425 original tokens from each already-ranked "
                "500-token chunk, including its original heading. No additional embedding is created."
            ),
            table(
                [
                    "Cohort",
                    "Cap",
                    "Method",
                    "Against",
                    "Questions",
                    "Wins/losses",
                    "95% source-cluster interval",
                    "Mean token change",
                ],
                [
                    [
                        z["cohort"],
                        z["cap"],
                        z["arm"],
                        z["baseline"],
                        z["n"],
                        f"{z['wins']}/{z['losses']}",
                        z["interval"],
                        z["meanTokenChange"],
                    ]
                    for z in morphology
                    if z["cohort"] in ("all", "standalone")
                ],
            ),
        ]
    )
    (ROOT / "readout.md").write_text("\n\n".join(text) + "\n")


if __name__ == "__main__":
    run()
