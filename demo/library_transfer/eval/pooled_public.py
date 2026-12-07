"""Pool the two nominated named-file replications, preserving source-level uncertainty and observed resource costs."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from statistics import mean, median, quantiles

import study

from demo.library_transfer.analysis import paired


def p95(vals):
    return quantiles(vals, n=100, method="inclusive")[94] if len(vals) > 1 else vals[0]


def summarize(rows):
    usage = Counter()
    for z in rows:
        usage.update(z["usage"])
    total = usage["input_tokens"] + usage["output_tokens"]
    seconds = [z["elapsedMs"] / 1000 for z in rows]
    combined = [(z["elapsedMs"] + z["openingMs"]) / 1000 for z in rows]
    return dict(
        n=len(rows),
        supported=sum(z["supported"] for z in rows),
        correct=sum(z["correct"] for z in rows),
        followupCalls=sum(z["followupCalls"] for z in rows),
        sourceTokensMean=mean(z["sourceTokens"] for z in rows),
        providerTokenTotals=dict(usage),
        meanFullProviderTokens=total / len(rows),
        meanUncachedInputTokens=(usage["input_tokens"] - usage["cached_input_tokens"]) / len(rows),
        summedNativeSeconds=sum(seconds),
        medianNativeSeconds=median(seconds),
        p95NativeSeconds=p95(seconds),
        meanOpeningRetrievalMs=mean(z["openingMs"] for z in rows),
        medianOpeningPlusNativeSeconds=median(combined),
        p95OpeningPlusNativeSeconds=p95(combined),
        supportedPerMillionFullModelTokens=1e6 * sum(z["supported"] for z in rows) / total,
    )


def utc(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


def pool():
    all_rows = []
    bad = set()
    clusters = {}
    arms = ["flat", "nearby", "structure"]
    spans = {}
    hashes = {}
    for letter in "BC":
        out = study.root_for("interactive-" + letter.lower())
        design, packets = study.verify_seal(out)
        initial = study.root_for(design["openingStage"]) / "reader-packets.json"
        raw = {r["id"]: r["arms"] for r in study.read(initial)}
        tags = design["initialResolvedDocuments"]
        reviews = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
        sensitivity = study.read(out / "validity-sensitivity.json")
        bad.update(letter + "-" + k for k in sensitivity["excluded"])
        starts = []
        ends = []
        for a in study.read(out / "answers.json"):
            qid = a["id"]
            uid = letter + "-" + qid
            arm = a["arm"]
            packet = packets[qid]
            assert tags[qid] == raw[qid][arm]["resolvedDocument"] and raw[qid][arm]["text"] == packet[arm]["text"]
            clusters[uid] = letter + "/" + tags[qid]
            grade = reviews[a["tier"], qid, arm]
            source_tokens = packet[arm]["tokens"] + sum(x["packet"]["tokens"] for x in a["followups"])
            all_rows.append(
                {
                    **a,
                    "id": uid,
                    "panel": letter,
                    "genre": packet["genre"],
                    "openingMs": raw[qid][arm]["retrievalMs"],
                    "sourceTokens": source_tokens,
                    "supported": grade["supported"],
                    "correct": grade["correct"],
                }
            )
            directory = out / "sessions" / a["receipt"]
            receipt = study.read(directory / "receipt.json")
            for z in receipt["attempts"]:
                end = (directory / f"attempt-{z['n']}.json").stat().st_mtime
                starts.append(end - z["elapsedMs"] / 1000)
                ends.append(end)
        first, last = min(starts), max(ends)
        spans[letter] = dict(
            nativeAnswers=len(reviews),
            physicalAttempts=len(starts),
            configuredWorkers=5,
            firstNativeStartUTC=utc(first),
            lastNativeEndUTC=utc(last),
            observedMinutes=(last - first) / 60,
            completedAnswersPerMinute=len(reviews) * 60 / (last - first),
            firstEpoch=first,
            lastEpoch=last,
            sumNativeSeconds=sum(r["elapsedMs"] for r in all_rows if r["panel"] == letter) / 1000,
        )
        hashes[letter] = {
            f: study.filehash(out / f)
            for f in ("freeze.json", "answers.json", "reviews.json", "validity-sensitivity.json")
        }
    assert len(all_rows) == 576 and len(clusters) == 96 and len(set(clusters.values())) == 48
    reports = {}
    for label, rs in [("all", all_rows), ("validitySensitivity", [r for r in all_rows if r["id"] not in bad])]:
        matches = defaultdict(dict)
        by_arm = defaultdict(list)
        by_family = defaultdict(list)
        by_tier = defaultdict(list)
        by_both = defaultdict(list)
        for r in rs:
            tier, kind, arm = r["tier"], r["genre"], r["arm"]
            matches[tier, r["id"]][arm] = r
            by_arm[arm].append(r)
            by_family[kind, arm].append(r)
            by_tier[tier, arm].append(r)
            by_both[kind, tier, arm].append(r)
        reports[label] = dict(
            questions=len({r["id"] for r in rs}),
            sourceDocuments=len({clusters[r["id"]] for r in rs}),
            byArm={a: summarize(v) for a, v in by_arm.items()},
            byFamily=[dict(genre=k, arm=a, **summarize(v)) for (k, a), v in sorted(by_family.items())],
            byTier=[dict(tier=k, arm=a, **summarize(v)) for (k, a), v in sorted(by_tier.items())],
            byFamilyTier=[dict(genre=k, tier=t, arm=a, **summarize(v)) for (k, t, a), v in sorted(by_both.items())],
            comparisons={base: paired(matches, base, "structure", clusters) for base in arms if base != "structure"},
        )
    wall = max(s["lastEpoch"] for s in spans.values()) - min(s["firstEpoch"] for s in spans.values())
    throughput = dict(
        stages=spans,
        combinedWallMinutes=wall / 60,
        combinedAnswersPerMinute=len(all_rows) * 60 / wall,
        interpretation="Two interleaved five-worker stages on a shared desktop.",
        clock="Start inferred from native elapsed time and original physical-attempt receipt close time.",
        scope="From first answer start through final answer end, including follow-ups and scheduling.",
    )
    result = dict(
        stagesSHA256=hashes,
        cohorts=reports,
        throughput=throughput,
        latency="Warm opening time plus the native process, including live follow-ups.",
        cost="Full tokens include cached input. End-to-end service billing and Azure throughput were not measured.",
    )
    out = study.RECORDS / "interactive-bc-pooled.json"
    study.write_once(out, result)
    for label, cohort in reports.items():
        print(
            label,
            {
                a: (
                    m["supported"],
                    m["n"],
                    round(m["meanFullProviderTokens"]),
                    round(m["medianOpeningPlusNativeSeconds"], 2),
                )
                for a, m in cohort["byArm"].items()
            },
        )
        print({a: (z["gainPP"], z["pairedClusterBootstrap95PP"]) for a, z in cohort["comparisons"].items()})
    print("Concurrent native answers per minute", round(throughput["combinedAnswersPerMinute"], 2))


if __name__ == "__main__":
    pool()
