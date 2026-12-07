"""Compare every registered question and the separately adjudicated public-service-valid subset."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

import study

from demo.library_transfer.analysis import paired
from demo.library_transfer.scoped.reader import Resolver


def run(stage, panel):
    out = study.root_for(stage)
    d, packets = study.verify_seal(out)
    audit = study.TRIAL / "public_panel" / f"audit-{panel.lower()}.json"
    audited = study.read(audit)
    invalid = {r["id"]: r["classification"] for r in audited["rows"] if r["classification"] != "valid"}
    assert len(packets) == 48 and set(invalid) <= set(packets) and len(invalid) == {"B": 7, "C": 10}[panel]
    meta = study.read(study.ROOT / d["fixture"] / "provenance.json")["files"]
    resolver = Resolver({f: z["title"] for f, z in meta.items()}, meta)
    cluster = {k: resolver.resolve(r["question"]).document for k, r in packets.items()}
    assert all(cluster.values())
    reviews = {(r["id"], r["tier"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    aa = study.read(out / "answers.json")
    reports = {}
    for label, exclude in [("registered", set()), ("validitySensitivity", set(invalid))]:
        matched = defaultdict(dict)
        per = defaultdict(list)
        breakdown = defaultdict(lambda: defaultdict(Counter))
        for a in aa:
            qid, tier, arm = a["id"], a["tier"], a["arm"]
            if qid in exclude:
                continue
            genre = packets[qid]["genre"]
            r = reviews[qid, tier, arm]
            matched[tier, qid][arm] = {**r, "genre": genre}
            per[arm].append((a, r))
            for group in [tier, genre]:
                bucket = breakdown[arm][group]
                bucket["n"] += 1
                bucket["supported"] += r["supported"]
                bucket["correct"] += r["correct"]
        metrics = {}
        for arm, rs in per.items():
            metrics[arm] = dict(
                n=len(rs),
                supported=sum(r["supported"] for a, r in rs),
                correct=sum(r["correct"] for a, r in rs),
                tiersAndFamilies=breakdown[arm],
                optionalCalls=sum(a["followupCalls"] for a, r in rs),
                meanFullTokens=mean(a["usage"]["input_tokens"] + a["usage"]["output_tokens"] for a, r in rs),
                medianNativeSeconds=median(a["elapsedMs"] for a, r in rs) / 1000,
            )
        comparisons = {
            f"{arm} vs {b}": paired(matched, b, arm, cluster)
            for arm in d["arms"]
            if arm not in {"flat", "nearby"}
            for b in ("flat", "nearby")
        }
        reports[label] = dict(
            questions=len(packets) - len(exclude),
            sourceDocuments=len({cluster[k] for k in packets if k not in exclude}),
            metrics=metrics,
            paired=comparisons,
        )
    study.write_once(
        out / "validity-sensitivity.json",
        dict(
            audit=str(audit.relative_to(study.ROOT)),
            auditSHA256=study.filehash(audit),
            excluded=invalid,
            results=reports,
        ),
    )
    for label, res in reports.items():
        print(stage, label, res["questions"], {a: [m["supported"], m["n"]] for a, m in res["metrics"].items()})


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--stage", required=True)
    c.add_argument("--panel", choices=["B", "C"], required=True)
    a = c.parse_args()
    run(a.stage, a.panel)
