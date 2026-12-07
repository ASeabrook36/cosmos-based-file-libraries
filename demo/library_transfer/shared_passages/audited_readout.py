"""Join the 12 source-audited benchmark questions with the unchanged primary answer receipts."""

from collections import Counter
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.shared_passages import audited_grades as audit
from demo.library_transfer.shared_passages import native, trial
from demo.library_transfer.versioned_library import shared_reference_audit

NAMES = {
    "flat": "Original passages",
    "near": "Passages with neighbors",
    "compact": "Exact repeated words cited once",
    "withoutPointers": "Repeated words omitted",
    "reinvest": "Saved space filled with additional evidence",
}


def build():
    dest = audit.OUT
    scores = study.read(dest / "results.json")
    detail = study.read(dest / "reviews.json")
    primary = study.read(native.OUT / "reviews.json")
    assert scores["officialSHA"] == study.filehash(native.OUT / "reviews.json")
    assert scores["reviewSHA"] == study.filehash(dest / "reviews.json")
    assert detail["cardsSHA256"] == study.filehash(dest / "cards.json")
    assert detail["answersSHA256"] == study.filehash(native.OUT / "answers.json")
    assert primary["answersSHA256"] == study.filehash(native.OUT / "answers.json")
    source = {r["id"]: r for r in study.read(shared_reference_audit.OUT / "review.json")["rows"]}
    answers = {(r["id"], r["tier"], r["arm"]): r for r in study.read(native.OUT / "answers.json") if r["id"] in source}
    official = {(r["id"], r["tier"], r["arm"]): r for r in primary["rows"] if r["id"] in source}
    audited = {(r["id"], r["tier"], r["arm"]): r for r in detail["rows"]}
    expected = {(q, t, a) for q in source for t in ("luna", "sol") for a in trial.ARMS}
    assert set(answers) == set(official) == set(audited) == expected and len(answers) == 120
    transitions = {}
    counts = scores["groups"]["all"]
    assert counts["n"] == 24
    report = [
        "# Independent source grading of revision compression",
        "",
        "Two models answered twelve previously unused questions from the larger 48-question compression study. "
        "Each domain contributed one question in each of six published categories. Before seeing retrieval results, "
        "an independent audit checked every benchmark reference against the original dated files. Eight references "
        "were supported as written, two needed a first-observed-snapshot qualification and two contained a materially "
        "misleading detail. Every count below includes 24 question-and-model outcomes per reader. "
        "[Original-file audit](../shared-revision-reading/independent-reference-audit/review.json)",
        "",
        "| Supplied evidence | Fully supported, source audit | Fully supported, official grading | "
        "Grounded including partial replies | Justified withholding | Median answer seconds | Mean provider tokens |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for a in trial.ARMS:
        stats = counts["methods"][a]
        ks = sorted(k for k in expected if k[2] == a)
        change = Counter()
        for k in ks:
            # Failure on a source condition never acquires credit in either scoring system.
            old = official[k]["supported"] and not answers[k]["failed"]
            new = audited[k]["supported"]
            change["both" if old and new else "officialOnly" if old else "auditOnly" if new else "neither"] += 1
        assert stats["officialSupported"] == change["both"] + change["officialOnly"]
        assert stats["supported"] == change["both"] + change["auditOnly"]
        usage = [answers[k]["usage"] for k in ks]
        elapsed = median(answers[k]["elapsedMs"] / 1000 for k in ks)
        total = mean(v["input_tokens"] + v["output_tokens"] for v in usage)
        report.append(
            f"| {NAMES[a]} | {stats['supported']} | {stats['officialSupported']} | "
            f"{stats['grounded']} | {stats['justifiedAbstention']} | {elapsed:.1f} | {total:,.0f} |"
        )
        transitions[a] = dict(change)
    report += [
        "",
        "Fully supported requires a complete substantive reply, factual agreement with the original sources and "
        "citations to the evidence the answering model actually received. A faithful partial answer can be grounded. "
        "A justified withholding can accompany a complete, properly qualified answer. The provider-token and time "
        "columns measure the answering call, including its instructions and reply. Review calls are separate. "
        "[Frozen criteria and corrected source readings](protocol.json)",
        "",
        "| Reader | Source audit, legal / 12 | Software / 12 | Smaller model / 12 | Larger model / 12 | "
        "Paired gains / losses against original passages | 95% interval for change, percentage points |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for a in trial.ARMS:
        cells = [scores["groups"][g]["methods"][a]["supported"] for g in ("Legal", "Software", "luna", "sol")]
        diff = counts["pairedVsFlat"].get(a)
        pair = f"{diff['wins']} / {diff['losses']}" if diff else "—"
        ci = ", ".join(f"{v:+.1f}" for v in diff["pairedClusterBootstrap95PP"]) if diff else "—"
        report.append(f"| {NAMES[a]} | " + " | ".join(map(str, cells)) + f" | {pair} | {ci} |")
    report += [
        "",
        "Intervals resample whole questions within each domain and keep both answers to a question together. "
        "Twelve questions leave substantial uncertainty. The sample was allocated by published category. "
        "[Paired intervals and included-usage receipts](results.json)",
        "",
        "The two flat-to-pointer losses both occurred on the smaller model. On the legal question, the compressed "
        "answer named paragraph 19 as the missing text behind an ellipsis. Its cited passage did not identify "
        "the missing paragraph. On the Kubernetes question, both replies found the weighted configuration by v1.33 "
        "and withheld a claim about its first release. Both received credit for factual correctness and citations. "
        "The flat reply explicitly named the missing interval and passed completeness by two votes to one. The two "
        "pointer reviewers judged the transition unresolved. This one outcome depends on how a bounded reply is "
        "graded. [Blind votes and original wording](reviews.json)",
        "",
        "| Previously audited reference status | Source-audited supported replies by method, in table order | "
        "Official supported replies in the same order | Outcomes per method |",
        "|---|---|---|---:|",
    ]
    for k, name in (
        ("supported", "Supported as written"),
        ("supported_with_snapshot_scope", "Snapshot scope needed"),
        ("materially_misleading", "Materially misleading detail"),
    ):
        group = scores["groups"][k]
        vals = [group["methods"][a] for a in trial.ARMS]
        report.append(
            f"| {name} | "
            + " / ".join(str(v["supported"]) for v in vals)
            + " | "
            + " / ".join(str(v["officialSupported"]) for v in vals)
            + f" | {group['n']} |"
        )
    number = len({r["receipt"] for r in answers.values()})
    receipts = len(detail["receipts"])
    report += [
        "",
        f"The 120 logical answers used {number} distinct native answer receipts. The independent blind grading "
        f"used {detail['uniqueCards']} distinct source-and-answer cards, {receipts} accepted grading batches, "
        f"and third assessments on {detail['adjudications']} cards. Every original grade is retained. "
        "[Anonymous cards](cards.json) · [Individual votes](reviews.json) "
        "· [Official grades](../shared-revision-native/reviews.json)",
    ]
    join = [
        dict(
            id=q,
            tier=t,
            arm=a,
            referenceStatus=source[q]["decision"],
            auditSupported=audited[q, t, a]["supported"],
            officialSupported=official[q, t, a]["supported"] and not answers[q, t, a]["failed"],
            grounded=audited[q, t, a]["grounded"],
            justifiedAbstention=audited[q, t, a]["justifiedAbstention"],
            card=audited[q, t, a]["card"],
            receipt=answers[q, t, a]["receipt"],
        )
        for q, t, a in sorted(expected)
    ]
    study.write_once(
        dest / "joined-audit.json",
        dict(transitions=transitions, resultsSHA256=study.filehash(dest / "results.json"), rows=join),
    )
    content = "\n".join(report) + "\n"
    path = dest / "readout.md"
    if path.exists():
        assert path.read_text() == content
    else:
        path.write_text(content)
    print(content)


if __name__ == "__main__":
    build()
