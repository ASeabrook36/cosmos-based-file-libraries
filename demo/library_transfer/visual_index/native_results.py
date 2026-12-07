"""Score answer quality and account for provider work, including failed source-only attempts."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf.outcomes import extra

from . import prepare, text_rank


def run(universe):
    root = study.root_for("visual-library-native-" + universe)
    source = root / "reviews-with-status.json"
    reserve = {r["id"]: r for r in study.read(prepare.OUT / "native-reserve.json")["rows"]}
    groups = defaultdict(lambda: defaultdict(dict))
    source_files = {q: r["file"] for q, r in reserve.items()}
    transports = defaultdict(list)
    for p in sorted((root / "transport-archive").rglob("transport.json")):
        meta = study.read(p)
        assert meta["completed"] == 0 and not meta["usageReported"]
        transports[meta["label"]].append(meta)
    rows = []
    for r in study.read(source)["rows"]:
        ref = reserve[r["id"]]
        usage = Counter(r.get("usage", {}))
        additional, failed = extra(root, r["label"])
        usage.update(additional)
        transport_ms = sum(a["elapsedMs"] for a in transports[r["label"]])
        row = dict(
            tier=r["tier"], id=r["id"], arm=r["arm"], physical=r["physical"], genre=ref["collection"],
            supported=r["category"] == "correct_fully_supported", missingGrade=r["category"] is None,
            correct=r["category"] in ("correct_fully_supported", "correct_insufficient_citation"),
            failed=r["status"] != "answered", rejectedAttempts=failed, usage=dict(usage),
            seconds=r["elapsedMs"] / 1000 if "elapsedMs" in r else None,
            archivedTransportSeconds=transport_ms / 1000,
            recordedAnswerAttemptSeconds=(r.get("elapsedMs", 0) + transport_ms) / 1000,
        )
        rows.append(row)
        for group in {"all", r["tier"], ref["panel"], ref["collection"], ref["collection"] + "/" + ref["panel"]}:
            groups[group][r["tier"], r["id"]][r["arm"]] = row
    arms = study.read(prepare.OUT / "native-reserve.json")["confirmatoryReaders"]
    report = {}
    for group, cases in groups.items():
        stats = {}
        for arm in arms:
            values = [r[arm] for r in cases.values()]
            times = [v["seconds"] for v in values if v["seconds"] is not None]
            usage = [v["usage"] for v in values]
            stats[arm] = dict(
                n=len(values), correct=sum(v["correct"] for v in values), supported=sum(v["supported"] for v in values),
                missingGrade=sum(v["missingGrade"] for v in values), rejected=sum(v["rejectedAttempts"] for v in values),
                terminalFailures=sum(v["failed"] for v in values), medianSuccessfulSeconds=median(times) if times else None,
                meanProviderTokens=mean(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usage),
                meanRecordedAnswerAttemptSeconds=mean(v["recordedAnswerAttemptSeconds"] for v in values),
            )
        main = arms[-1]
        report[group] = dict(stats=stats, paired={arm: paired(cases, arm, main, source_files) for arm in arms[:-1]})
    study.write_once(root / "results.json", dict(
        groups=report, rows=rows, distinctResponses=len({r["physical"] for r in rows}),
        logicalComparisons=len(rows), reviews=study.filehash(source),
        transportAttempts=sum(a["attempts"] for attempts in transports.values() for a in attempts),
        transportSeconds=sum(a["elapsedMs"] for attempts in transports.values() for a in attempts) / 1000,
        limitation="Questions originally assumed the source file was open. Full support requires the intended source. "
                   "Time covers successful final calls and is descriptive on the shared host.",
    ))
    print(universe, report["all"]["stats"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("universe", choices=text_rank.UNIVERSES)
    run(p.parse_args().universe)
