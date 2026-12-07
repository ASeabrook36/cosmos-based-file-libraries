"""Source-only audit of date, column and unit context in published financial table projections."""

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from . import study
from .append_outcomes import citations
from .append_prepare import PANELS


def load_rows(panel, corpus):
    annotations = study.read(Path(__file__).with_name("append_finance_headers.json"))
    rows = {}
    files = {}
    for name, doc in annotations["panels"][panel].items():
        path = corpus / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == doc["sha256"]
        lines = path.read_text().splitlines()
        files[name] = lines
        for group in doc["groups"]:
            cols = tuple(group["columnLines"])
            context = cols + tuple(group["additionalContextLines"])
            for n in range(group["from"], group["through"] + 1):
                assert (name, n) not in rows
                assert all(lines[i - 1].startswith("|") for i in (n, *context))
                rows[name, n] = (cols, context)
    assert set(files) == {p.name for p in corpus.glob("finance-*.md")}
    return rows, files


def coverage(sources, files):
    intervals = defaultdict(list)
    for s in sources:
        name = s["document"]
        if name not in files:
            continue
        n = s["start_line"]
        assert n == s["end_line"]
        lo, hi = s["start_char"], s["end_char"]
        assert files[name][n - 1][lo:hi] == s["text"] and lo < hi
        intervals[name, n].append((lo, hi))
    complete = set()
    for (name, n), spans in intervals.items():
        end = 0
        for lo, hi in sorted(spans):
            if lo > end:
                break
            end = max(end, hi)
        if end == len(files[name][n - 1]):
            complete.add((name, n))
    return set(intervals), complete


def audit_packet(view, rows, files):
    touched, full = coverage(view["sources"], files)
    evidence = {}
    for name, n in touched & rows.keys():
        cols, context = rows[name, n]
        evidence[name, n] = {
            "rowComplete": (name, n) in full,
            "columnsComplete": all((name, i) in full for i in cols),
            "contextComplete": all((name, i) in full for i in context),
        }
    return evidence


def add_counts(counts, observed):
    counts["queries"] += 1
    counts["queriesWithDataRows"] += bool(observed)
    counts["rowOccurrences"] += len(observed)
    for label, key in (("Row", "rowComplete"), ("Columns", "columnsComplete"), ("Context", "contextComplete")):
        miss = sum(not v[key] for v in observed.values())
        counts["rowsMissing" + label] += miss
        counts["queriesMissing" + label] += bool(miss)


def is_cited(spans, line):
    return any(lo <= line <= hi for lo, hi in spans)


def audit(panel, graded=False):
    base = study.root_for("append-" + panel)
    design, qs = study.verify_seal(base)
    fixture = study.ROOT / design["fixture"]
    rows, files = load_rows(panel, fixture / "corpus")
    genres = {g["id"]: g["genre"] for g in study.read(fixture / "gold.json")}
    packets = defaultdict(dict)
    stats = defaultdict(Counter)
    pairs = defaultdict(Counter)
    for qid, views in qs.items():
        scopes = ["all"]
        if genres[qid] == "finance":
            scopes.append("financeQuestions")
        for arm in design["arms"]:
            source_rows = audit_packet(views[arm], rows, files)
            packets[qid][arm] = source_rows
            for scope in scopes:
                add_counts(stats[scope + "/" + arm], source_rows)
        for seed in ("structure", "raw_multiscale"):
            before = packets[qid][seed]
            after = packets[qid][seed + "_append"]
            assert before.keys() <= after.keys()
            for scope in scopes:
                c = pairs[scope + "/" + seed]
                for label, key in (("Columns", "columnsComplete"), ("Context", "contextComplete")):
                    assert all(not v[key] or after[r][key] for r, v in before.items())
                    c["seedRowsMissing" + label] += sum(not v[key] for v in before.values())
                    c["sameRowsStillMissing" + label] += sum(not after[r][key] for r in before)
                    c["addedRowsMissing" + label] += sum(not after[r][key] for r in after.keys() - before.keys())
                c["seedRows"] += len(before)
                c["newRows"] += len(after.keys() - before.keys())
    report = {
        "panel": panel,
        "method": (
            "Source-only physical rows from all financial table files, including pipe tables without Markdown "
            "alignment rules. Each data row counts once per query. A complete column line must be visible "
            "in full, unioning exact source slices. Context also requires full date framing, unit and "
            "subgroup lines where applicable. A particular question may require only some of these labels."
        ),
        "financialFiles": len(files),
        "distinctSourceDataRows": len(rows),
        "counts": dict(stats),
        "seedPreservation": dict(pairs),
    }
    if graded:
        answers = study.read(base / "answers.json")
        reviews = {(a["tier"], a["id"], a["arm"]): a for a in study.read(base / "reviews.json")["rows"]}
        citation_stats = defaultdict(Counter)
        for a in answers:
            t, q, arm = a["tier"], a["id"], a["arm"]
            spans = citations(a["answer"], files)
            if genres[q] != "finance":
                continue
            count = citation_stats[t + "/" + arm]
            count["answers"] += 1
            count["fullySupportedAnswers"] += reviews[t, q, arm]["supported"]
            count["answersWithRecognizedFinancialFileCitation"] += bool(spans)
            observed = packets[q][arm]
            mentioned = {r: v for r, v in observed.items() if is_cited(spans.get(r[0], ()), r[1])}
            count["answersWithRecognizedVisibleDataRowCitation"] += bool(mentioned)
            count["citedVisibleDataRows"] += len(mentioned)
            for (name, n), v in mentioned.items():
                cols, context = rows[name, n]
                for label, key, reqs in (("Columns", "columnsComplete", cols), ("Context", "contextComplete", context)):
                    count["citedRowsMissingVisible" + label] += not v[key]
                    count["citedRowsCoveringVisible" + label] += v[key] and all(is_cited(spans[name], i) for i in reqs)
        report["citationCountsFinanceQuestions"] = dict(citation_stats)
        report["citationScope"] = (
            "Recognized explicit filename and physical line or line range. Equivalent freeform citations "
            "are judged in the native rubric. Multiple rows in a broad citation count individually. "
            "These are descriptive source-reference counts, not new blind answer grades."
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    p.add_argument("--graded", action="store_true")
    opts = p.parse_args()
    out = study.root_for("append-" + opts.panel)
    dest = out / ("finance-citations.json" if opts.graded else "finance-exposure.json")
    study.write_once(dest, audit(opts.panel, opts.graded))
    print(dest)
