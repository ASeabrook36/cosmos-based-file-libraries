"""Compare page image and text readers, retaining failed source-only turns and their provider usage."""

import argparse
import ast
import gzip
import json
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import ocr_control, prepare, search


def extra(stage, label):
    total = Counter()
    events = []
    rejected_runs = 0
    for f in (stage / "protocol-exclusions" / label).glob("*.json"):
        r = study.read(f)
        events.extend(r["eventHashes"])
        total.update(r["usage"])
        rejected_runs += 1
    end = stage / "terminal-exclusions" / (label + ".json")
    if end.exists():
        r = study.read(end)["observed"]
        events.extend(r["eventHashes"])
        total.update(r["usage"])
        rejected_runs += 1
    assert len(events) == len(set(events)), "event charged twice"
    return total, rejected_runs


def run(repaired):
    root = ocr_control.OUT if repaired else prepare.OUT
    labels = {(r["doc_id"], r["question"]): r for r in study.read(prepare.DATA / "mmlong-samples-v2.json")}
    records = []
    for p in "AB":
        stage = study.root_for(("published-pdf-ocr-" if repaired else "published-pdf-") + p.lower())
        source = {
            r["id"]: r
            for f in (root / p / "openings").glob("*.json.gz")
            for r in json.loads(gzip.decompress(f.read_bytes()))["rows"]
            if r["native"]
        }
        graded = study.read(stage / "reviews-with-status.json")["rows"]
        assert len(source) == 28 and len(graded) == 280
        for r in graded:
            row = source[r["id"]]
            ref = labels[row["document"], row["question"]]
            usage = Counter(r.get("usage", {}))
            excluded, failed = extra(stage, r["label"])
            donor = stage / "reused" / r["label"] / "lineage.json"
            if donor.exists():
                info = study.read(donor)
                original = study.root_for(info["stage"])
                assert info["path"] == r["label"] and info["originalHash"] == study.filehash(
                    original / "sessions" / r["label"] / "receipt.json"
                )
                inherited, n = extra(original, r["label"])
                failed += n
                excluded.update(inherited)
            usage.update(excluded)
            n = sum(usage.get(k, 0) for k in ("input_tokens", "output_tokens"))
            valid = r["category"] is not None
            supported = r["category"] == "correct_fully_supported"
            records.append(
                dict(
                    id=r["id"],
                    tier=r["tier"],
                    arm=r["arm"],
                    genre=row["genre"],
                    document=row["document"],
                    panel=p,
                    supported=supported,
                    correct=valid and r["category"] != "incorrect",
                    missingGrade=not valid,
                    firstAttemptSupported=supported and not failed,
                    protocolFailure=r["status"] != "answered",
                    rejectedAttempts=failed,
                    meanEligibleTokens=n,
                    providerUsage=dict(usage),
                    rejectedUsage=dict(excluded),
                    measuredFinalSeconds=r["elapsedMs"] / 1000 if r.get("elapsedMs") is not None else None,
                    sourceTokens=row["views"][r["arm"]]["tokens"],
                    imageBytes=row["image"]["bytes"] if r["arm"] == "pageImage" else 0,
                    answerable=str(ref["answer"]).strip().casefold() != "not answerable",
                    sourceKinds=ast.literal_eval(ref["evidence_sources"]),
                    sourcePages=ast.literal_eval(ref["evidence_pages"]),
                )
            )
    groups = {
        g: [r for r in records if g == "all" or r["panel"] == g or r["tier"] == g or r["genre"] == g]
        for g in ["all", "A", "B", *study.native.MODELS, *sorted({r["genre"] for r in records})]
    }
    groups["answerable"] = [r for r in records if r["answerable"]]
    groups["null"] = [r for r in records if not r["answerable"]]
    for kind in sorted({k for r in records for k in r["sourceKinds"]}):
        groups["evidence/" + kind] = [r for r in groups["answerable"] if kind in r["sourceKinds"]]
    groups["only prose"] = [r for r in groups["answerable"] if set(r["sourceKinds"]) == {"Pure-text (Plain-text)"}]
    groups["multiple pages"] = [r for r in groups["answerable"] if len(set(r["sourcePages"])) > 1]
    out = {}
    for group, rs in groups.items():
        comparisons = {}
        data = defaultdict(dict)
        files = {}
        for r in rs:
            data[r["tier"], r["id"]][r["arm"]] = r
            files[r["id"]] = r["document"]
        if not data:
            continue
        for a in search.ARMS:
            if a != "pageImage":
                comparisons[a] = paired(data, a, "pageImage", files)
        stats = {}
        for a in search.ARMS:
            vs = [r for r in rs if r["arm"] == a]
            times = [r["measuredFinalSeconds"] for r in vs if r["measuredFinalSeconds"] is not None]
            stats[a] = dict(
                n=len(vs),
                supported=sum(r["supported"] for r in vs),
                correct=sum(r["correct"] for r in vs),
                firstAttemptSupported=sum(r["firstAttemptSupported"] for r in vs),
                failedAnswer=sum(r["protocolFailure"] for r in vs),
                missingGrade=sum(r["missingGrade"] for r in vs),
                rejectedAttempts=sum(r["rejectedAttempts"] for r in vs),
                meanAccountedTokens=mean(r["meanEligibleTokens"] for r in vs),
                medianSuccessfulCallSeconds=median(times) if times else None,
                measuredTimes=len(times),
            )
        out[group] = dict(statistics=stats, pageVs=comparisons)
    study.write_once(
        root / "supported-answers.json",
        dict(
            rows=records,
            groups=out,
            policy="Source-only failures and unresolved reviews count as unsupported. First-attempt sensitivity "
            "also counts any initially rejected source-only turn as unsupported. Token cost charges rejected "
            "model calls. Successful final-call latency excludes time in rejected attempts and reviews.",
        ),
    )
    print(root.name, out["all"]["statistics"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ocr", action="store_true")
    run(cli.parse_args().ocr)
