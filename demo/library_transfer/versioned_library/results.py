"""Compare fully supported answers with the same question, model, and release across readers."""

from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.published_pdf.outcomes import extra

from . import native, prepare, reader


def summarize(rows, clusters):
    stats = {}
    for arm in reader.ARMS:
        group = [v[arm] for v in rows.values()]
        times = [r["seconds"] for r in group if r["seconds"] is not None]
        stats[arm] = dict(
            n=len(group),
            correct=sum(r["correct"] for r in group),
            fullySupported=sum(r["supported"] for r in group),
            failed=sum(r["failed"] for r in group),
            meanInput=mean(r["usage"].get("input_tokens", 0) for r in group),
            meanOutput=mean(r["usage"].get("output_tokens", 0) for r in group),
            meanCached=mean(r["usage"].get("cached_input_tokens", 0) for r in group),
            meanEvidenceTokens=mean(r["evidenceTokens"] for r in group),
            medianSuccessfulSeconds=median(times) if times else None,
        )
    return dict(stats=stats, deltaVs={arm: paired(rows, arm, "differences", clusters) for arm in reader.ARMS[:-1]})


def run():
    groups = defaultdict(lambda: defaultdict(dict))
    clusters = {}
    costs = {}
    receipts = {}
    for domain in prepare.REVISIONS:
        base = prepare.OUT / domain
        out = native.stage(domain)
        by = {r["id"]: r for r in study.read(base / "strata.json")}
        views = {r["id"]: r for r in load(base / "packets.json.gz")}
        quality = study.read(out / "published-key-audit.json")
        grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
        answers = study.read(out / "answers.json")
        receipts[domain] = dict(
            answers=study.filehash(out / "answers.json"),
            reviews=study.filehash(out / "reviews.json"),
            physicalAnswers=len({r["receipt"] for r in answers}),
            logicalAnswers=len(answers),
        )
        for a in answers:
            key, tier, arm = a["id"], a["tier"], a["arm"]
            clusters[key] = key
            g = grades[tier, key, arm]
            usage = Counter(a["usage"])
            rejected, _ = extra(out, a["receipt"])
            usage.update(rejected)
            row = dict(
                supported=g["supported"] and not a["failed"],
                correct=g["correct"] and not a["failed"],
                usage=dict(usage),
                failed=a["failed"],
                seconds=a["elapsedMs"] / 1000 if a["elapsedMs"] is not None else None,
                evidenceTokens=views[key]["views"][arm]["tokens"],
                genre=domain,
            )
            labels = {
                "all",
                domain,
                tier,
                domain + "/" + tier,
                "panel-" + by[key]["panel"],
                by[key]["category"],
                "key-" + quality[key],
            }
            if views[key]["views"]["differences"]["sha"] != views[key]["views"]["inventory"]["sha"]:
                labels.add("paired-change-opening-differs")
            for label in labels:
                groups[label][tier, key][arm] = row
        cost = study.read(base / "ingestion.json")
        search = study.read(base / "search-cost.json")
        costs[domain] = dict(
            ingestion=cost,
            medianElapsedMs={k: median(r[k] for r in search) for k in search[0] if k != "id"},
            incrementalEncodeSecondsPerQuery={
                str(n): cost["encoding"]["changes"]["seconds"] / n for n in (10, 100, 1000, 10000)
            },
        )
    result = dict(
        groups={k: summarize(v, clusters) for k, v in groups.items()},
        cost=costs,
        receipts=receipts,
        uncertainty="Question-cluster intervals keep both model tiers paired. "
        "Two domains and repeated authorities limit transfer.",
        infrastructure="Local measured builds. Per-query amortization divides the extra encoding seconds by the "
        "number of queries before rebuild. Filesystem occupancy and service costs in Cosmos were not measured.",
    )
    study.write_once(prepare.OUT / "supported-answers.json", result)
    print(result["groups"]["all"]["stats"], flush=True)


if __name__ == "__main__":
    run()
