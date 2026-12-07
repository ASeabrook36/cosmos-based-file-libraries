"""Recheck duplicate-title reader activation locally without model calls or publication of source text."""

import argparse
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_source_context import ContextClient

from fli_demo.masthead_source_mcp import library

MODULE = "fli_demo.masthead_source_mcp"
ARMS = ("governing_context", "first_lines", "masthead_context")


def run(study, works):
    corpus = study / "corpus"
    manifest = load(study / "evaluation/manifest.json")
    assert manifest["documents"] == {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")}
    questions = load(study / "evaluation/questions.json")
    assert digest((study / "evaluation/questions.json").read_bytes()) == manifest["questionsSHA256"]
    known = {q["id"]: q["question"] for q in questions}
    openings = set(known.values())
    reformulations = set()
    trace_info = {}
    frequency = Counter()
    for work in works:
        n = 0
        query_calls = 0
        for p in sorted(work.rglob("answers/*.json")):
            item = load(p)
            if known.get(item["id"]) != item["question"]:
                raise ValueError("Wrong question snapshot for retrieved trace")
            n += 1
            for obs in item["observations"]:
                query = obs.get("arguments", {}).get("query")
                if query is None:
                    continue
                query_calls += 1
                frequency[query] += 1
                if query != item["question"]:
                    reformulations.add(query)
        trace_info[work.name] = {"answers": n, "observedSearchCalls": query_calls}
    context = library(corpus, "masthead_context").context
    duplicate = len(context.files)
    eligible = sum(
        bool(f.front and any(not context.equivalent(f.front, h.front) for h in context.families[f.document]))
        for f in context.files.values()
    )
    clients = {arm: ContextClient(corpus, arm, MODULE) for arm in ARMS}
    comparisons = {}
    try:
        for q in sorted(openings | reformulations):
            packets = [clients[a].call("search_passages", {"query": q}) for a in ARMS]
            results = [digest(encode(packet).encode()) for packet in packets]
            comparisons[digest(q.encode())] = {
                "opening": q in openings,
                "observedReformulation": q in reformulations,
                "observedCallCount": frequency[q],
                "responseHashes": dict(zip(ARMS, results, strict=True)),
            }
    finally:
        for c in clients.values():
            c.close()
    totals = {}
    for label, items in [
        ("openings", [x for x in comparisons.values() if x["opening"]]),
        ("uniqueReformulations", [x for x in comparisons.values() if x["observedReformulation"]]),
    ]:
        totals[label] = {"queries": len(items)}
        for a, b in [(ARMS[0], ARMS[1]), (ARMS[0], ARMS[2]), (ARMS[1], ARMS[2])]:
            totals[label][a + "Versus" + b + "Different"] = sum(
                x["responseHashes"][a] != x["responseHashes"][b] for x in items
            )
    return {
        "manifestSHA256": digest((study / "evaluation/manifest.json").read_bytes()),
        "documents": len(manifest["documents"]),
        "sourcesWithSharedTitle": duplicate,
        "sourcesWithDifferentEligibleMasthead": eligible,
        "governingAndMastheadGuaranteedEqualForEveryQuery": eligible == 0,
        "threeArmsGuaranteedEqualForEveryQueryFromAbsenceOfTitleCollisions": duplicate == 0,
        "traceInputCounts": trace_info,
        "totals": totals,
        "queryDigests": comparisons,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--work", type=Path, nargs="+", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    v = run(a.study, a.work)
    save(a.output, v)
    print(encode(v["totals"]))


if __name__ == "__main__":
    main()
