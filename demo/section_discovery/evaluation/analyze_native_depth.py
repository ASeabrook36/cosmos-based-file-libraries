"""Trace which original lines a native depth choice supplied beyond its paired search-only session."""

from __future__ import annotations

import argparse
import itertools
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_native_depth import CONFIGS, MODELS, lines, normalize_citation_dashes
from run_pilot import citations
from select_native_depth import build

from fli_demo.file_library_mcp import FileLibraryServer
from fli_demo.section_discovery import load_sections


def ranges(source_lines):
    result = []
    for filename, positions in itertools.groupby(sorted(source_lines), key=lambda x: x[0]):
        for _, run in itertools.groupby(enumerate(n for _, n in positions), key=lambda item: item[1] - item[0]):
            numbers = [n for i, n in run]
            result.append(f"{filename}:L{numbers[0]}-L{numbers[-1]}")
    return result


def bounded_lines(refs, lengths):
    return {
        (doc, n)
        for doc, start, end in refs
        if doc in lengths and 0 < start <= end
        for n in range(start, min(end, lengths[doc]) + 1)
    }


def trace(row, lengths):
    seen, depth, calls = set(), set(), []
    cited = bounded_lines(citations(normalize_citation_dashes(row["answer"])), lengths)
    for index, action in enumerate(row["calls"], 1):
        if not action["successfulEvidence"]:
            continue
        refs = set().union(*(citations(c) for c in action["originalCitations"]))
        visible = bounded_lines(refs, lengths)
        new = visible - seen
        assert len(new) == action["newSourceLines"] and len(new & cited) == action["newSourceLinesAlsoCited"]
        if action["tool"] in {"open_section", "inspect_context"}:
            depth.update(new)
            calls.append((index, action["tool"], new))
        seen.update(visible)
    return seen, depth, cited, calls


def all_facts_correct(row):
    grade = row.get("grade", {}).get("grade", {})
    return bool(grade.get("claims")) and all(f["correct"] for f in grade["claims"])


def opening_opportunities(case, corpus):
    """Replay every initially offered source anchor using either one first page or the original governing query."""
    query = {"query": case["question"]}
    server = FileLibraryServer(corpus, "adaptive")
    try:
        original = server.call("search_passages", query)
        opening = lines(original["sources"])
        required = {
            c["id"]: {(s["file"], n) for s in c["evidence"] for n in range(s["start"], s["end"] + 1)}
            for c in case["claims"]
            if c.get("evidence") and not c.get("abstention")
        }
        available = {k for k, v in required.items() if v <= opening}
        choices = {}
        for tool in ["open_section", "inspect_context"]:
            gains = {}
            for source in original["sources"]:
                anchor = source["citation"]
                args = {"citation": anchor}
                if tool == "inspect_context":
                    args.update(query)
                candidate = FileLibraryServer(corpus, "adaptive", 2)
                try:
                    assert candidate.call("search_passages", query) == original
                    visible = lines(candidate.call(tool, args)["sources"])
                finally:
                    candidate.library.db.close()
                newly_complete = sorted(
                    k for k, v in required.items() if k not in available and v <= (opening | visible)
                )
                if newly_complete:
                    gains[anchor] = newly_complete
            choices[tool] = gains
        return {"factsInOpening": sorted(available), "positiveAnnotatedFacts": len(required), "possibleGains": choices}
    finally:
        server.library.db.close()


def pair_evidence(search, adaptive, lengths, case):
    search_seen, _, _, _ = trace(search, lengths)
    adaptive_seen, from_depth, cited, calls = trace(adaptive, lengths)
    exclusive = from_depth - search_seen
    annotations = {
        claim["id"]: bounded_lines([(e["file"], e["start"], e["end"]) for e in claim["evidence"]], lengths)
        for claim in case["claims"]
        if claim.get("evidence") and not claim.get("abstention")
    }
    return {
        "id": adaptive["id"],
        "category": adaptive["category"],
        "searchPass": search["pass"],
        "adaptivePass": adaptive["pass"],
        "searchFactsCorrect": all_facts_correct(search),
        "adaptiveFactsCorrect": all_facts_correct(adaptive),
        "depthChoice": adaptive["depthChoice"],
        "searchStoppedAtOpening": search["openingMatches"] and search.get("evidenceCalls") == 1,
        "adaptiveStoppedAtOpening": adaptive["openingMatches"] and adaptive.get("evidenceCalls") == 1,
        "sameVerbatimOpening": (
            search["openingMatches"]
            and adaptive["openingMatches"]
            and search["openingPacketSHA256"] == adaptive["openingPacketSHA256"]
        ),
        "searchUniqueSourceLines": len(search_seen),
        "adaptiveUniqueSourceLines": len(adaptive_seen),
        "firstDeliveredByDepth": len(from_depth),
        "depthExclusiveVersusSearch": len(exclusive),
        "depthExclusiveCitedRanges": ranges(exclusive & cited),
        "positiveAnnotatedFactsAvailableOnlyInAdaptive": sorted(
            k for k, lines in annotations.items() if lines <= adaptive_seen and not lines <= search_seen
        ),
        "positiveAnnotatedFactsAvailableOnlyInSearch": sorted(
            k for k, lines in annotations.items() if lines <= search_seen and not lines <= adaptive_seen
        ),
        "actions": [
            {
                "call": i,
                "tool": name,
                "newSourceLines": len(new),
                "newCitedRange": ranges(new & cited),
                "newCitedRangeAbsentFromSearch": ranges((new & cited) - search_seen),
            }
            for i, name, new in calls
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--libraries", type=Path, required=True)
    p.add_argument("--scorecard", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    primary = load(a.scorecard)
    assert primary["freeze"]["selection"] == build(a.libraries)
    rows = {(r["model"], r["config"], r["id"]): r for r in primary["trials"]}
    cases, lengths, openings = {}, {}, {}
    for name, selection in primary["freeze"]["selection"]["cohorts"].items():
        library = a.libraries / name
        cases.update({c["id"]: c for c in load(library / "evaluation/gold.json")})
        corpus = library / "corpus"
        lengths[name] = {s.document.name: len(s.document.lines) for s in load_sections(corpus)}
        for case in selection["selected"]:
            q = case["id"]
            openings[q] = opening_opportunities(cases[q], corpus)
    output = {}
    for model in MODELS:
        pairs, totals, categories = [], Counter(), {}
        for q in sorted(k[2] for k in rows if k[:2] == (model, "adaptive")):
            base, adaptive = (rows[model, k, q] for k in CONFIGS)
            comparison = pair_evidence(base, adaptive, lengths[adaptive["cohort"]], cases[q])
            pairs.append(comparison)
            for prop in [
                "searchPass",
                "adaptivePass",
                "searchFactsCorrect",
                "adaptiveFactsCorrect",
                "searchStoppedAtOpening",
                "adaptiveStoppedAtOpening",
            ]:
                totals[prop] += comparison[prop]
            totals["sameVerbatimOpening"] += comparison["sameVerbatimOpening"]
            totals["adaptiveOnlyPass"] += adaptive["pass"] and not base["pass"]
            totals["searchOnlyPass"] += base["pass"] and not adaptive["pass"]
            totals["citedDepthExclusiveRanges"] += bool(comparison["depthExclusiveCitedRanges"])
            totals["receivedDepthExclusiveLines"] += bool(comparison["depthExclusiveVersusSearch"])
            use = categories.setdefault(comparison["category"], Counter())
            use[comparison["depthChoice"]] += 1
        output[model] = {"totals": dict(totals), "choiceByCategory": categories, "pairs": pairs}
    save(
        a.output,
        {
            "scorecardSHA256": digest(a.scorecard.read_bytes()),
            "method": (
                "Depth-exclusive lines were first supplied by an adaptive depth call and were never seen in the "
                "paired independent search-only session. A citation intersecting these lines is an observable use. "
                "Answer differences reflect two independent model sessions. Annotated facts require every original "
                "range in the author's rubric, which can omit alternative sufficient evidence."
            ),
            "openingOpportunityMethod": (
                "Post-hoc local replay of each source citation in the verbatim opening. Count only cases where one "
                "first section page or the governing lookup with the original question supplies all listed ranges "
                "for an additional positive fact. Further reformulations and alternative evidence can also suffice."
            ),
            "openingOpportunities": openings,
            "byModel": output,
        },
    )
    print(encode({m: z["totals"] for m, z in output.items()}))


if __name__ == "__main__":
    main()
