"""Trace original-source acquisition, exclusive citations and per-model cost proxies for contextual search."""

import argparse
import itertools
import math
import re
import statistics
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_pilot import citations
from score_pilot import TOKENIZER

from fli_demo.governing_source_mcp import library as governing_library
from fli_demo.masthead_source_mcp import library as masthead_library
from fli_demo.source_context_mcp import ContextLibrary


def source_lines(row):
    return {(row["document"], n) for n in range(row["start_line"], row["end_line"] + 1)}


def claim_lines(claim):
    return {(e["file"], n) for e in claim["evidence"] for n in range(e["start"], e["end"] + 1)}


class OpeningAudit:
    def __init__(self, corpus, arms, module="fli_demo.source_context_mcp"):
        factories = {
            "fli_demo.source_context_mcp": ContextLibrary,
            "fli_demo.governing_source_mcp": governing_library,
            "fli_demo.nearby_control_mcp": governing_library,
            "fli_demo.masthead_source_mcp": masthead_library,
        }
        self.libraries = {arm: factories[module](corpus, arm) for arm in arms}
        self.comparison = None
        self.comparison_name = None
        if module == "fli_demo.masthead_source_mcp":
            self.comparison = self.libraries.get("governing_context") or governing_library(corpus, "governing_context")
            self.comparison_name = "masthead_context"
        elif "governing_context" in arms:
            self.comparison = self.libraries.get("context") or ContextLibrary(corpus, "context")
            self.comparison_name = "governing_context"
        self.governing_changes = {}
        self.cache = {}
        self.substantive = {
            (p.name, n)
            for p in corpus.glob("*.md")
            for n, line in enumerate(p.read_text().splitlines(), 1)
            if line.strip() and not re.fullmatch(r"\s*\|[ |:\-]+\|\s*", line)
        }

    def trace(self, arm, observation):
        query = observation["arguments"]["query"]
        cache_key = arm, query
        if cache_key not in self.cache:
            try:
                if arm == "nearby":
                    packet = self.libraries[arm].search(query)
                    explain = [
                        {
                            "citation": source["citation"],
                            "selection": [
                                {"line": n, "relation": "nearby"}
                                for n in range(source["start_line"], source["end_line"] + 1)
                            ],
                        }
                        for source in packet["sources"][observation["baseCount"] :]
                    ]
                else:
                    packet, explain = self.libraries[arm].packet(query)
            except ValueError as exc:
                packet, explain = {"error": str(exc)}, []
            self.cache[cache_key] = packet, explain
        packet, explain = self.cache[cache_key]
        if digest(encode(packet).encode()) != observation["responseSHA256"]:
            raise ValueError("Current replay differs from the original action")
        n = observation["baseCount"]
        originals = packet.get("sources", [])
        extra = {s["citation"]: s for s in originals[n:]}
        if set(extra) != {s["citation"] for s in explain}:
            raise ValueError("Every appended original needs its selecting source and relation")
        annotations = {}
        for e in explain:
            source = extra[e["citation"]]
            for reason in e["selection"]:
                key = source["document"], reason["line"]
                assert source["start_line"] <= reason["line"] <= source["end_line"]
                annotations.setdefault(key, set()).add(reason["relation"])
        return originals[:n], originals[n:], annotations, packet

    def governing_changed(self, query):
        if self.comparison is None:
            return False
        if query not in self.governing_changes:
            try:
                self.governing_changes[query] = self.libraries[self.comparison_name].search(
                    query
                ) != self.comparison.search(query)
            except ValueError:
                self.governing_changes[query] = False
        return self.governing_changes[query]

    def close(self):
        for library in self.libraries.values():
            library.db.close()
        if self.comparison and self.comparison not in self.libraries.values():
            self.comparison.db.close()


def packet_tokens(rows):
    return sum(len(TOKENIZER.encode(s["text"], disallowed_special=())) for s in rows)


def acquisition(row, case, trace):
    required = {c["id"]: claim_lines(c) for c in case["claims"] if c.get("evidence") and not c.get("abstention")}
    substantive = {k: lines & trace.substantive for k, lines in required.items()}
    annotated = set().union(*required.values())
    # The annotation can list several noncontiguous required ranges for a single material fact.
    base, added, reasons = set(), set(), {}
    source_tokens = extra_tokens = repeated_result_tokens = 0
    latest = []
    opening = {}
    diagnostics = Counter()
    for index, observation in enumerate(row["actions"]):
        originals, extra, annotations, packet = trace.trace(row["arm"], observation)
        changed = trace.governing_changed(observation["arguments"]["query"])
        if trace.comparison_name:
            diagnostics["queriesChangedBy_" + trace.comparison_name] += changed
        for s in originals:
            base.update(source_lines(s))
        for s in extra:
            added.update(source_lines(s))
        for k, values in annotations.items():
            reasons.setdefault(k, set()).update(values)
        source_tokens += packet_tokens(originals)
        supplemental_tokens = packet_tokens(extra)
        extra_tokens += supplemental_tokens
        diagnostics["supplements"] += len(extra)
        diagnostics["supplementsOutsideListedEvidence"] += sum(not (source_lines(s) & annotated) for s in extra)
        if row["arm"] == "nearby" and "error" not in packet:
            structure = trace.libraries["nearby"].packet(observation["arguments"]["query"])[0]
            allowance = packet_tokens(structure["sources"][len(originals) :])
            assert supplemental_tokens <= allowance
            diagnostics["nearbyAvailableTokens"] += allowance
            diagnostics["nearbyPositiveBudgetCalls"] += allowance > 0
            diagnostics["nearbyUnderBudgetCalls"] += supplemental_tokens < allowance
        # All earlier tool responses are shown on every subsequent decision in this evaluator.
        latest.append(len(TOKENIZER.encode(encode(packet), disallowed_special=())))
        repeated_result_tokens += sum(latest)
        if index == 0:
            opening = {
                "base": sorted(k for k, lines in required.items() if lines <= base),
                "withContext": sorted(k for k, lines in required.items() if lines <= (base | added)),
                "substantiveBase": sorted(k for k, lines in substantive.items() if lines <= base),
                "substantiveWithContext": sorted(k for k, lines in substantive.items() if lines <= (base | added)),
                "addedLines": len(added),
                "supplementMechanismChangedPacket": changed,
                "supplementalSourceTokens": supplemental_tokens,
                "supplements": len(extra),
                "supplementsOutsideListedEvidence": diagnostics["supplementsOutsideListedEvidence"],
                "relationsByLine": dict(Counter(r for values in reasons.values() for r in values)),
            }
    final_base = {k for k, lines in required.items() if lines <= base}
    final_actual = {k for k, lines in required.items() if lines <= (base | added)}
    final_substantive_base = {k for k, lines in substantive.items() if lines <= base}
    final_substantive_actual = {k for k, lines in substantive.items() if lines <= (base | added)}
    exclusive = sorted(final_actual - final_base)
    cited_lines = {
        (document, line) for document, start, end in citations(row["answer"]) for line in range(start, end + 1)
    }
    diagnostics["allRequestedFactsCorrect"] = all(c["correct"] for c in row["claims"])
    diagnostics["allRequestedFactsCorrectAndSupported"] = all(c["correct"] and c["supported"] for c in row["claims"])
    diagnostics["strictFailuresWithAllRequestedFactsCorrectAndSupported"] = (
        diagnostics["allRequestedFactsCorrectAndSupported"] and not row["pass"]
    )
    diagnostics["trialsWithUndeliveredCitation"] = bool(row["invalidCitations"])
    diagnostics["initialBlindReviewsDisagreeOnWholePass"] = len(set(row["blindReviews"][:2])) > 1
    for doc, start, end in row["invalidCitations"]:
        lines = {(doc, n) for n in range(start, end + 1)}
        if end >= start and lines <= (base | added):
            diagnostics["undeliveredSpansWhollyVisibleAcrossMultipleResults"] += 1
        else:
            diagnostics["undeliveredSpansWithUnseenLinesOrReversedBounds"] += 1
    return {
        "id": row["id"],
        "repeat": row["repeat"],
        "wholePass": row["pass"],
        "diagnostics": dict(diagnostics),
        "factCount": len(required),
        "opening": opening,
        "finalAllSpansInOrdinaryHits": sorted(final_base),
        "finalAllSpansInActualPacket": sorted(final_actual),
        "finalSubstantiveInOrdinaryHits": sorted(final_substantive_base),
        "finalSubstantiveInActualPacket": sorted(final_substantive_actual),
        "factsCompletedOnlyWithAttachment": exclusive,
        "correctAndCitedFactsCompletedOnlyWithAttachment": sorted(
            c["id"] for c in row["claims"] if c["id"] in exclusive and c["correct"] and c["supported"]
        ),
        "exclusiveAnswerCitations": row["citedOnlyThroughAttachment"],
        "newLinesAtFinal": len(added - base),
        "relationsAmongAdditionalLinesActuallyCited": dict(
            Counter(r for k in ((added - base) & cited_lines) for r in reasons.get(k, set()))
        ),
        "passageTextTokensAcrossCalls": source_tokens,
        "attachmentTextTokensAcrossCalls": extra_tokens,
        "repeatedToolPacketTokensAcrossDecisions": repeated_result_tokens,
        "searches": len(row["actions"]),
        "answerInput": row["usage"]["input_tokens"],
        "answerCachedInput": row["usage"].get("cached_input_tokens", 0),
        "answerOutput": row["usage"]["output_tokens"],
        "modelSeconds": row["modelSeconds"],
        "wallSeconds": row["wallSeconds"],
    }


def totals(rows):
    passes = sum(r["wholePass"] for r in rows)
    inputs = sum(r["answerInput"] for r in rows)
    cached = sum(r["answerCachedInput"] for r in rows)
    total = {
        "trials": len(rows),
        "strictPasses": passes,
        "positiveFactsWithListedEvidence": sum(r["factCount"] for r in rows),
        "initialCompleteListedFactsWithoutAttachment": sum(len(r["opening"]["base"]) for r in rows),
        "initialCompleteListedFactsWithDeliveredContext": sum(len(r["opening"]["withContext"]) for r in rows),
        "finalCompleteListedFactsWithoutAttachment": sum(len(r["finalAllSpansInOrdinaryHits"]) for r in rows),
        "finalCompleteListedFactsWithDeliveredContext": sum(len(r["finalAllSpansInActualPacket"]) for r in rows),
        "initialSubstantiveListedFactsWithoutAttachment": sum(len(r["opening"]["substantiveBase"]) for r in rows),
        "initialSubstantiveListedFactsWithContext": sum(len(r["opening"]["substantiveWithContext"]) for r in rows),
        "finalSubstantiveListedFactsWithoutAttachment": sum(len(r["finalSubstantiveInOrdinaryHits"]) for r in rows),
        "finalSubstantiveListedFactsWithContext": sum(len(r["finalSubstantiveInActualPacket"]) for r in rows),
        "fullyEarnedFactsCompletedOnlyWithAttachment": sum(
            len(r["correctAndCitedFactsCompletedOnlyWithAttachment"]) for r in rows
        ),
        "trialsCitingAReferenceExclusiveToAttachment": sum(bool(r["exclusiveAnswerCitations"]) for r in rows),
        "searches": sum(r["searches"] for r in rows),
        "ordinaryPassageTextTokens": sum(r["passageTextTokensAcrossCalls"] for r in rows),
        "attachmentTextTokens": sum(r["attachmentTextTokensAcrossCalls"] for r in rows),
        "toolPacketTokensRepeatedAcrossDecisions": sum(r["repeatedToolPacketTokensAcrossDecisions"] for r in rows),
        "providerInputTokens": inputs,
        "providerCachedInputTokens": cached,
        "providerUncachedInputTokens": inputs - cached,
        "providerOutputTokens": sum(r["answerOutput"] for r in rows),
        "providerInputTokensPerStrictPass": round(inputs / passes, 1) if passes else None,
        "medianWallSeconds": round(statistics.median(r["wallSeconds"] for r in rows), 2),
    }
    relation_counts = Counter()
    diagnostics = Counter()
    for r in rows:
        relation_counts.update(r["relationsAmongAdditionalLinesActuallyCited"])
        diagnostics.update(r["diagnostics"])
    total["relationsOnExclusivelyAddedLinesInAnswerCitations"] = dict(relation_counts)
    total["diagnostics"] = dict(diagnostics)
    return total


def case_differences(by_policy, questions, a, b):
    out = {}
    for q in questions:
        selected = [[r for r in by_policy[arm] if r["id"] == q] for arm in (a, b)]
        diffs = [sum(r["wholePass"] for r in items) for items in selected]
        if diffs[0] != diffs[1]:
            out[q] = {
                "passCounts": diffs,
                "openingAdditionalFacts": sorted(
                    set(selected[1][0]["opening"]["withContext"]) - set(selected[0][0]["opening"]["withContext"])
                ),
                "exclusiveCitationsInComparison": [r["exclusiveAnswerCitations"] for r in selected[1]],
            }
    return out


def equivalent_policy_variation(rows, reference, comparison):
    """Within-question allocation of four observed outcomes to two indistinguishable policies."""
    left = {r["id"]: [] for r in rows[reference]}
    right = {q: [] for q in left}
    for arm, group in ((reference, left), (comparison, right)):
        for r in rows[arm]:
            group[r["id"]].append(int(r["wholePass"]))
    if any(len(v) != 2 for group in (left, right) for v in group.values()):
        return None
    distribution = {0: 1}
    observed = 0
    for q in left:
        successes = sum(left[q]) + sum(right[q])
        observed += sum(right[q]) - sum(left[q])
        options = {
            2 * k - successes: math.comb(successes, k) * math.comb(4 - successes, 2 - k)
            for k in range(3)
            if k <= successes and 2 - k <= 4 - successes
        }
        updated = Counter()
        for previous, histories in distribution.items():
            for delta, ways in options.items():
                updated[previous + delta] += histories * ways
        distribution = updated
    total = sum(distribution.values())

    def quantile(level):
        so_far = 0
        for effect, ways in sorted(distribution.items()):
            so_far += ways
            if so_far / total >= level:
                return round(100 * effect / (2 * len(left)), 2)

    return {
        "reference": reference,
        "comparison": comparison,
        "uniqueQuestions": len(left),
        "observedStrictPassDifferencePoints": round(100 * observed / (2 * len(left)), 2),
        "withinQuestionReallocation95RangePoints": [quantile(0.025), quantile(0.975)],
        "twoSidedConditionalTailProbability": round(
            sum(v for k, v in distribution.items() if abs(k) >= abs(observed)) / total, 6
        ),
        "interpretation": (
            "The readers produce identical evidence for every query in this corpus. The interval reallocates "
            "the four observed repeats per question under exchangeability. Provider scheduling and cache can vary."
        ),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scorecard", type=Path, required=True)
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    report = load(args.scorecard)
    inputs = report["freeze"]
    gold_path = args.study / "evaluation/gold.json"
    assert digest(gold_path.read_bytes()) == inputs["manifest"]["goldSHA256"]
    corpus = args.study / "corpus"
    assert {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")} == inputs["manifest"]["documents"]
    gold = {q["id"]: q for q in load(gold_path)}
    trace = OpeningAudit(corpus, inputs["arms"], inputs["module"])
    result = {}
    distinct_openings = {}
    try:
        for model in inputs["answerModels"]:
            rows = {arm: [] for arm in inputs["arms"]}
            for row in report["trials"]:
                if row["model"] != model:
                    continue
                parsed = acquisition(row, gold[row["id"]], trace)
                opening = distinct_openings.setdefault(row["arm"], {}).setdefault(row["id"], parsed["opening"])
                assert opening == parsed["opening"]
                rows[row["arm"]].append(parsed)
            result[model] = {
                "byArm": {arm: totals(values) for arm, values in rows.items()},
                "changedQuestions": {
                    f"{a} vs {b}": case_differences(rows, gold, a, b) for a, b in itertools.combinations(rows, 2)
                },
                "trials": rows,
            }
            if trace.comparison:
                subsets = {}
                for arm, values in rows.items():
                    groups = {"changed": [], "identical": []}
                    for r in values:
                        label = "changed" if r["opening"]["supplementMechanismChangedPacket"] else "identical"
                        groups[label].append(r)
                    subsets[arm] = {label: totals(selected) for label, selected in groups.items() if selected}
                result[model]["byOpeningChangedBy_" + trace.comparison_name] = subsets
            if {"context", "governing_context"} <= rows.keys() and not any(
                trace.libraries["governing_context"].context.registers.values()
            ):
                result[model]["indistinguishablePolicies"] = equivalent_policy_variation(
                    rows, "context", "governing_context"
                )
    finally:
        trace.close()
    save(
        args.output,
        {
            "scorecardSHA256": digest(args.scorecard.read_bytes()),
            "uniqueOpenings": distinct_openings,
            "byModel": result,
            "interpretation": (
                "A listed fact can require several original ranges. Other equivalent sources can earn a pass. "
                "An exclusive citation identifies supplied evidence; it does not prove the answer depended on it. "
                "Provider usage includes repeated decision input, CLI overhead and eligible cached input. "
                "Visible packet tokens are measured separately with cl100k_base. No dollar conversion."
            ),
        },
    )


if __name__ == "__main__":
    main()
