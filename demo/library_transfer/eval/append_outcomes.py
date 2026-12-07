"""Audit exact source coverage, file scope, header availability, incremental ranking and paired native support."""

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median, quantiles

from demo.library_transfer import analysis

from . import study
from .append_prepare import PANELS
from .compact_outcomes import metrics


def record_key(r):
    return r["document"], r["rowLine"], r["headerLine"]


def citations(answer, documents):
    """Recognize explicit file and line references. Equivalent unsupported formats remain for the blind grader."""
    names = defaultdict(list)
    for d in documents:
        for n in {d, Path(d).name}:
            names[n.casefold()].append(d)
    unique = {n: ds[0] for n, ds in names.items() if len(ds) == 1}
    pattern = (
        r"(?<![\w./-])("
        + "|".join(re.escape(n) for n in sorted(unique, key=len, reverse=True))
        + r")`?\s*[:#]\s*(?:lines?\s*|L)?(\d+)(?:\s*[-–—]\s*L?(\d+))?"
    )
    visible = defaultdict(list)
    for m in re.finditer(pattern, answer, re.I):
        lo, hi = int(m[2]), int(m[3] or m[2])
        if lo <= hi:
            visible[unique[m[1].casefold()]].append((lo, hi))
    return visible


def summarize(panel, graded):
    out = study.root_for("append-" + panel)
    design, qs = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    lines = {
        f.relative_to(fixture / "corpus").as_posix(): f.read_text().splitlines()
        for f in (fixture / "corpus").rglob("*")
        if f.suffix in {".md", ".txt"}
    }
    notes = {q["id"]: q["arms"] for q in study.read(out / "row-and-rank-audit.json")}
    receipt_file = study.read(out / "reader-packets.json")
    raw = {r["id"]: r["arms"] for r in receipt_file}
    report = {"panel": panel, "questions": len(qs), "documents": len(lines), "seeds": {}}
    for seed in ("structure", "raw_multiscale"):
        counts = Counter()
        ms = defaultdict(list)
        token = []
        expanded = []
        for qid, q in qs.items():
            a = notes[qid][seed]
            before = {record_key(r): r["entireHeaderVisible"] for r in a["seedRows"]}
            after = {record_key(r): r["entireHeaderVisible"] for r in a["outputRows"]}
            absent = {k for k, v in before.items() if not v}
            counts["seedRows"] += len(before)
            counts["seedRowsMissingHeaderBefore"] += len(absent)
            counts["sameSeedRowsMissingHeaderAfter"] += sum(not after[k] for k in before)
            assert all(not v or after[k] for k, v in before.items())
            counts["seedPacketsWithMissingHeaderBefore"] += bool(absent)
            counts["seedPacketsWithMissingHeaderAfter"] += any(not after[k] for k in before)
            counts["allRowsAfter"] += len(after)
            counts["allRowsMissingHeaderAfter"] += sum(not v for v in after.values())
            counts["newRowsAfter"] += len(after.keys() - before.keys())
            counts["newRowsWithoutHeader"] += sum(not after[k] for k in after.keys() - before.keys())
            counts["identicalText"] += a["identicalText"]
            counts["sourceSlicesBefore"] += len(q[seed]["sources"])
            counts["sourceSlicesAfter"] += len(q[seed + "_append"]["sources"])
            b = analysis.packet_result(gold[qid], q[seed], lines).get("wholeWitnessesExposed")
            c = analysis.packet_result(gold[qid], q[seed + "_append"], lines).get("wholeWitnessesExposed")
            if b is not None:
                counts["coordinateKeyedQuestions"] += 1
                counts["allEvidenceBefore"] += b
                counts["allEvidenceAfter"] += c
                assert not b or c
            token.append(q[seed]["tokens"])
            expanded.append(q[seed + "_append"]["tokens"])
            for k in ("seedRankMs", "seedRenderMs", "additionalStructureRankMs", "augmentationMs"):
                ms[k].append(a[k])
        report["seeds"][seed] = dict(
            counts=dict(counts),
            meanTokensBefore=round(mean(token), 2),
            meanTokensAfter=round(mean(expanded), 2),
            timeMs={
                k: dict(
                    mean=round(mean(v), 2),
                    p50=round(median(v), 2),
                    p95=round(quantiles(v, n=100, method="inclusive")[94], 2),
                )
                for k, v in ms.items()
            },
        )
    if not graded:
        return report
    reviews = study.read(out / "reviews.json")
    data = defaultdict(dict)
    aa = {(a["tier"], a["id"], a["arm"]): a for a in study.read(out / "answers.json")}
    header_stats = defaultdict(Counter)
    reasons = []
    for r in reviews["rows"]:
        t, qid, arm = r["tier"], r["id"], r["arm"]
        a = aa[t, qid, arm]
        note = notes[qid][arm.removesuffix("_append")]
        data[t, qid][arm] = {
            **r,
            **a,
            "genre": gold[qid]["genre"],
            "packetTokens": qs[qid][arm]["tokens"],
            "retrievalMs": raw[qid][arm]["retrievalMs"],
        }
        spans = citations(a["answer"], lines)
        stats = header_stats[t + "/" + arm]
        stats["answers"] += 1
        stats["answersWithRecognizedFileLine"] += bool(spans)
        displayed = note["outputRows" if arm.endswith("_append") else "seedRows"]
        stats["answersWithVisibleTableRows"] += bool(displayed)
        for row in displayed:
            doc = row["document"]
            if not any(lo <= row["rowLine"] <= hi for lo, hi in spans.get(doc, ())):
                continue
            stats["explicitlyCitedVisibleDataRows"] += 1
            present = row["entireHeaderVisible"]
            stats["citedRowWithHeaderUnavailable"] += not present
            named = any(lo <= row["headerLine"] <= hi for lo, hi in spans.get(doc, ()))
            stats["citedRowWithEntireHeaderVisibleAndAlsoCited"] += present and named
            stats["citedRowWithVisibleHeaderNotCited"] += present and not named
        if not r["supported"] and re.search(r"\b(?:headers?|column labels?|row labels?)\b", r["reason"], re.I):
            reasons.append(dict(tier=t, id=qid, arm=arm, reason=r["reason"]))
    clusters = {q: q for q in qs}
    if panel == "external-c-scoped":
        clusters = {q: raw[q]["structure"]["resolvedDocument"] for q in qs}
    report["metrics"] = {
        t + "/" + a: metrics([v[a] for (ti, _), v in data.items() if ti == t])
        for t in study.native.MODELS
        for a in design["arms"]
    }
    report["paired"] = {s: analysis.paired(data, s, s + "_append", clusters) for s in ("structure", "raw_multiscale")}
    report["canonicalCitationAudit"] = {
        "scope": (
            "Explicit native filename:line ranges only. Citations equivalent under the blind rubric may use "
            "other syntax. A cited row does not always require the header for the given claim."
        ),
        "counts": {k: dict(v) for k, v in header_stats.items()},
        "blindUnsupportedReasonsMentioningHeaders": reasons,
    }
    report["physicalAnswerSessions"] = len(list((out / "sessions/answer").rglob("receipt.json")))
    report["uniqueThreadsIncludingParents"] = len({a["thread"] for a in aa.values()})
    report["logicalAnswers"] = len(aa)
    report["blindReviews"] = {k: reviews[k] for k in ("uniqueCases", "reusedCases", "adjudicatedCases")}
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    p.add_argument("--graded", action="store_true")
    a = p.parse_args()
    result = summarize(a.panel, a.graded)
    path = study.root_for("append-" + a.panel) / ("append-comparison.json" if a.graded else "append-exposure.json")
    study.write_once(path, result)
    print(path)
    for s, v in result["seeds"].items():
        print(s, v["counts"], flush=True)
