"""Audit lookup evidence, usage and paired compact trajectories without grading answers."""

from __future__ import annotations

import argparse
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import audit as primary  # noqa: E402

base = primary.trial
OUT = base.OUT / "recovery"


def matches_original(packet, family):
    positions = primary.by_line(packet["sources"])
    docs = {
        doc: (base.HERE / "fixture" / family / "originals" / doc).read_text().splitlines()
        for doc in {name for name, _ in positions}
    }
    for (doc, n), text in positions.items():
        assert docs[doc][n - 1] == text
    if "match" not in packet["metadata"]:
        return 0
    match = packet["metadata"]["match"]
    rows = match.get("rows", [])
    assert match["includedRows"] == len(rows)
    if match["matchedRows"] is not None:
        assert match["includedRows"] <= match["matchedRows"]
    if match["complete"]:
        assert match["offset"] == 0 and match["includedRows"] == match["matchedRows"]
    for r in rows:
        doc, n, h = r["document"], r["rowLine"], r["headerLine"]
        assert primary.trial.previous.original_header(docs[doc], n) == h
        assert (doc, h) in positions and (doc, n) in positions
        alias = packet["labels"][doc][str(n)]
        assert "[" + alias + "] " in packet["view"]
    return len(rows)


def evidence(gold, r):
    opening = primary.covers(gold, r["searches"][0]["sources"])
    final = primary.covers(gold, [s for p in r["searches"] for s in p["sources"]])
    return {
        "facts": len(final),
        "openingFacts": sum(opening),
        "finalFacts": sum(final),
        "openingComplete": all(opening),
        "finalComplete": all(final),
    }


def analyze(tier):
    trace = primary.traces(tier, OUT)
    gold = {q["id"]: q for path in (base.HERE / "fixture").glob("*/gold.json") for q in base.read(path)}
    control_file = base.OUT / tier / "traces.json.gz"
    controls = {r["id"]: r for r in primary.traces(tier) if r["arm"] == "compact"} if control_file.is_file() else {}
    cases = []
    statuses = Counter()
    used = Counter()
    extra = Counter()
    for r in trace:
        qid = r["id"]
        packets = r["searches"]
        info = evidence(gold[qid], r)
        lookups = [p for p in packets if p.get("action") == "lookup"]
        support = 0
        for p in lookups:
            statuses.update([p["metadata"].get("match", {}).get("status", "request_error")])
            support += matches_original(p, r["family"])
        with base.server_for(r["family"], "compact") as fresh:
            saved = r["binding"]["saved"]
            for alias, target in saved["citations"].items():
                assert fresh.call("open_row_citation", {"citation": alias, "binding": saved}) == fresh.call(
                    "open_row_citation", {"citation": target}
                )
        c = dict(
            id=qid,
            family=r["family"],
            **info,
            lookups=len(lookups),
            auditedReturnedRows=support,
            furtherSearches=len(packets) - 1 - len(lookups),
            turns=len(r["turns"]),
            usage=r["usage"],
            failure=r["failure"],
            unresolved=r["binding"]["saved"]["unresolved"],
            elapsedMs=r["elapsedMs"],
            lookupRecoveredFacts=0,
        )
        for i, p in enumerate(packets):
            if p.get("action") == "lookup":
                prior = [s for earlier in packets[:i] for s in earlier["sources"]]
                added = sum(primary.covers(gold[qid], [*prior, *p["sources"]])) - sum(primary.covers(gold[qid], prior))
                c["lookupRecoveredFacts"] += added
        if controls:
            other = controls[qid]
            assert r["question"] == other["question"] and base.timing_free(packets[0]) == base.timing_free(
                other["searches"][0]
            )
            c["compact"] = {
                **evidence(gold[qid], other),
                "usage": other["usage"],
                "turns": len(other["turns"]),
                "elapsedMs": other["elapsedMs"],
            }
            extra.update(other["usage"])
        used.update(r["usage"])
        cases.append(c)
    summary = {
        "cases": len(cases),
        "families": dict(Counter(c["family"] for c in cases)),
        "completedAnswers": sum(bool(r["answer"]) for r in trace),
        "failures": dict(Counter(r["failure"] for r in trace if r["failure"])),
        "unresolvedAliases": sum(len(c["unresolved"]) for c in cases),
        "lookupRequests": sum(c["lookups"] for c in cases),
        "casesUsingLookup": sum(bool(c["lookups"]) for c in cases),
        "lookupStatuses": dict(statuses),
        "lookupReturnedRowsAudited": sum(c["auditedReturnedRows"] for c in cases),
        "openingComplete": sum(c["openingComplete"] for c in cases),
        "finalComplete": sum(c["finalComplete"] for c in cases),
        "allFacts": sum(c["facts"] for c in cases),
        "openingFacts": sum(c["openingFacts"] for c in cases),
        "finalFacts": sum(c["finalFacts"] for c in cases),
        "newFactKeysDeliveredByLookup": sum(c["lookupRecoveredFacts"] for c in cases),
        "furtherOrdinarySearches": sum(c["furtherSearches"] for c in cases),
        "turns": sum(c["turns"] for c in cases),
        "usage": dict(used),
        "medianElapsedMs": statistics.median(c["elapsedMs"] for c in cases),
    }
    if controls:
        summary["pairedCompact"] = dict(
            finalComplete=sum(c["compact"]["finalComplete"] for c in cases),
            finalFacts=sum(c["compact"]["finalFacts"] for c in cases),
            completeOnlyWithRecovery=sum(c["finalComplete"] and not c["compact"]["finalComplete"] for c in cases),
            completeOnlyWithControl=sum(c["compact"]["finalComplete"] and not c["finalComplete"] for c in cases),
            turns=sum(c["compact"]["turns"] for c in cases),
            usage=dict(extra),
            medianElapsedMs=statistics.median(c["compact"]["elapsedMs"] for c in cases),
        )
    base.save(OUT / tier / "evidence-audit.json", {"summary": summary, "cases": cases})
    print(tier, base.json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", required=True, choices=base.MODELS)
    analyze(cli.parse_args().tier)
