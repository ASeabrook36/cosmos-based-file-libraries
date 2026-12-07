"""Audit exact WCA citations and edition provenance, with a blinded sensitivity re-review."""

from __future__ import annotations

import argparse
import copy
import itertools
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from evidence_audit import BASE, Evidence, rows_to_lines

sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from quota_cli import check_login, completion, digest, encode, field_schema, load, save  # noqa: E402
from run_pilot import (  # noqa: E402
    adjudication_flags,
    blind_packet,
    check_source_values,
    citations,
    delivered_span,
    opaque,
    original_rows,
    slug,
    whole_pass,
)
from run_source_context import JUDGE, JUDGE_NOTE, ContextPilot  # noqa: E402


def union_valid(citation, coordinates):
    doc, lo, hi = citation
    return lo <= hi and hi - lo < len(coordinates) and all((doc, n) in coordinates for n in range(lo, hi + 1))


def apply_union(raw_grade, item, case, lines):
    grade = copy.deepcopy(raw_grade)
    answer_cites = citations(item["answer"])
    absent = {c["id"] for c in case["claims"] if c.get("abstention") and case["unanswerable"]}
    invalid_support = False
    for claim in grade["claims"]:
        supplied = {ref for v in claim["citations"] for ref in citations(v)}
        valid = all(ref in answer_cites and union_valid(ref, lines) for ref in supplied)
        if claim["supported"] and (not claim["correct"] or not valid or not (supplied or claim["id"] in absent)):
            claim["supported"] = False
            invalid_support = True
    if any(not union_valid(ref, lines) for ref in answer_cites):
        grade["materialExtra"] = True
    return grade, invalid_support


def raw_reply(folder):
    receipt = load(folder / "receipt.json")
    raw = folder / receipt["output"]
    assert digest(raw.read_bytes()) == receipt["outputHash"]
    return load(raw)


def original_grade(folder, n):
    # The shared runner can request a repaired structured verdict if a reviewer omitted a fact ID.
    first = folder / f"judge-{n}"
    for child in (folder / f"judge-{n}-format-retry", first):
        if (child / "receipt.json").exists():
            return raw_reply(child)
    raise ValueError("Missing sealed review receipt")


def primary_union(work, item, case, lines):
    folder = work / "reviews" / opaque((case["id"], "passages", item["repeat"]))
    n = len(list(folder.glob("grade-*.json")))
    chosen = []
    for i in range(1, n + 1):
        raw = original_grade(folder, i)
        if sorted(c["id"] for c in raw["claims"]) != sorted(c["id"] for c in case["claims"]):
            # Locate the exact verified fallback without taking a stale malformed input.
            candidates = [
                p.parent
                for p in sorted(folder.glob(f"judge-{i}*/receipt.json"))
                if sorted(x["id"] for x in raw_reply(p.parent)["claims"]) == sorted(c["id"] for c in case["claims"])
            ]
            if len(candidates) != 1:
                raise ValueError("Could not find complete judge reply")
            raw = raw_reply(candidates[0])
        chosen.append(apply_union(raw, item, case, lines))
    disagree = adjudication_flags(chosen[0][0]) != adjudication_flags(chosen[1][0]) or chosen[0][1] or chosen[1][1]
    if disagree and len(chosen) < 3:
        return None
    return whole_pass(chosen[2 if disagree else 0][0])


def unique_key(row):
    return "/".join((row["model"], row["arm"], row["id"], str(row["repeat"])))


def audit_row(record, evidence, work):
    case = evidence.keys[record["id"]]
    policy_folder = work / record["model"] / record["arm"]
    item = load(policy_folder / "answers" / (slug((case["id"], "passages", record["repeat"])) + ".json"))
    sources = list(original_rows(item))
    check_source_values(sources, evidence.corpus)
    seen = rows_to_lines(sources)
    cited = citations(item["answer"])
    invalid = sorted(ref for ref in cited if not delivered_span(ref, sources))
    assert encode(invalid) == encode(record["invalidCitations"])
    invalid_union = sorted(ref for ref in cited if not union_valid(ref, seen))
    claims = {}
    covered = evidence.conditions(case, seen)
    for c in case["claims"]:
        decision = next(x for x in record["claims"] if x["id"] == c["id"])
        refs = {ref for val in decision["citations"] for ref in citations(val) if ref in cited}
        cited_lines = {(doc, n) for doc, lo, hi in refs if union_valid((doc, lo, hi), seen) for n in range(lo, hi + 1)}
        proof_files = {e["file"] for e in c["evidence"] if (e["start"], e["end"]) == (3, 3)}
        relevant = evidence.conditions({"claims": [c]}, cited_lines).get(c["id"], {})
        edition_files_with_rule = {
            r["file"]
            for r in c["evidence"]
            if not (r["start"] == r["end"] == 3)
            and any((r["file"], n) in cited_lines for n in range(r["start"], r["end"] + 1))
        }
        claims[c["id"]] = {
            "correct": decision["correct"],
            "supported": decision["supported"],
            "absent": bool(c.get("abstention")),
            "gradeCitations": sorted(refs),
            "requiresEditionFiles": sorted(proof_files),
            "allRequiredEditionStampsVisible": proof_files <= {f for f, n in seen if n == 3} if proof_files else None,
            "allRequiredEditionFilesHaveCitedRuleLine": proof_files <= edition_files_with_rule if proof_files else None,
            "listedSubstantiveRangesAvailable": covered.get(c["id"], {}).get("allListedRuleRangesInNamedEdition"),
            "identicalSubstantiveRangesAvailable": covered.get(c["id"], {}).get("allRuleRangesVerbatimInSomeEdition"),
            "allListedSubstantiveRangesCited": relevant.get("allListedRuleRangesInNamedEdition"),
            "correctEditionCitedButStampUnseen": bool(
                proof_files & edition_files_with_rule - {f for f, n in seen if n == 3}
            ),
        }
    union_pass = primary_union(policy_folder, item, case, seen)
    # Same grading inputs and review choice must reconstruct the official result without a changed citation predicate.
    if invalid == invalid_union and not any(
        ref not in cited or not delivered_span(ref, sources)
        for c in record["claims"]
        for value in c["citations"]
        for ref in citations(value)
    ):
        if union_pass is not None:
            assert union_pass == record["pass"]
    return {
        "key": unique_key(record),
        "id": case["id"],
        "arm": record["arm"],
        "model": record["model"],
        "repeat": record["repeat"],
        "category": case["category"],
        "strict": record["pass"],
        "mechanicalUnion": union_pass,
        "invalidInSingleRange": invalid,
        "invalidInUnion": invalid_union,
        "claims": claims,
        "followups": record["followupCalls"],
        "originalAnswerSHA256": digest(item["answer"].encode()),
        "allAnswerCitations": sorted(cited),
        "answerInputTokens": record["usage"]["input_tokens"],
        "answerSeconds": record["modelSeconds"],
    }


def select(rows):
    reasons = defaultdict(set)
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        recovered = {tuple(ref) for ref in r["invalidInSingleRange"]} - {tuple(ref) for ref in r["invalidInUnion"]}
        if r["mechanicalUnion"] is None or recovered:
            reasons[r["key"]].add("contiguous_union")
        claims = list(r["claims"].values())
        if any(c["correct"] and c["correctEditionCitedButStampUnseen"] for c in claims):
            groups[r["model"], r["arm"]]["edition_unseen"].append(r)
        if (
            not r["strict"]
            and all(c["correct"] for c in claims)
            and any(not c["supported"] and c["allRequiredEditionFilesHaveCitedRuleLine"] for c in claims)
        ):
            groups[r["model"], r["arm"]]["correct_but_disputed_edition_support"].append(r)
    # Maximum two independently chosen provenance cases per model/reader plus *all* fully delivered cross-window cites.
    for by_reason in groups.values():
        used = set()
        for kind, options in sorted(by_reason.items()):
            choices = sorted(
                (r for r in options if r["id"] not in used),
                key=lambda r: digest(("wca-source-audit-" + r["key"]).encode()),
            )
            if choices:
                chosen = choices[0]
                reasons[chosen["key"]].add(kind)
                used.add(chosen["id"])
    return {key: sorted(v) for key, v in sorted(reasons.items())}


BOOL = {"type": "boolean"}
STR = {"type": "string"}
CHECK_SCHEMA = field_schema(
    {
        "claims": {
            "type": "array",
            "items": field_schema(
                {
                    "id": STR,
                    "factCorrect": BOOL,
                    "supportedUsingVerifiedEdition": BOOL,
                    "supportedByAgentVisibleProvenance": BOOL,
                    "citations": {"type": "array", "items": STR},
                }
            ),
        },
        "materialExtra": BOOL,
        "reason": STR,
    }
)
PROMPT = (
    "Review the answer independently. Score all requested factual claims and material additions. Use only the "
    "supplied question, rubric, answer, verified original excerpt coordinates and edition information. Separate "
    "whether the fact is correct, whether the answer's inline citations actually support it using independently "
    "verified source edition identity, and whether the answerer could establish that identity from the originals it "
    "was shown. Publisher/source metadata marked reviewerOnly was never shown to the answerer. For a time-sensitive "
    "claim, it can validate the actual edition cited, but cannot count as proof that the answerer saw an edition "
    "label. If the user does not ask for an edition distinction, equivalent originals can support the fact. "
    "An empty-evidence abstention about an undisclosed local decision can be supported without a citation. "
    "Citations may span multiple adjacent excerpts of the same file if ALL cited original lines appeared in the "
    "supplied excerpts. A genuine gap or reversed range is invalid. Never attach a different policy or numeric "
    "claim to a source which does not say it. Give original answer citation strings under each claim.\n"
)
JUDGES = (
    "Evaluate the source record as a rigorous historical rulebook reviewer.",
    "Check every asserted outcome against authentic and actually supplied edition evidence.",
    "Resolve the case independently by checking each mandatory fact and citation.",
)


def package(key, args, evidence):
    model, arm, id_, rep = key.split("/")
    item = load(args.work / model / arm / "answers" / (slug((id_, "passages", int(rep))) + ".json"))
    gold = next(q for q in load(args.study / "evaluation/gold.json") if q["id"] == id_)
    packet = blind_packet(item, gold)
    originals = list(original_rows(item))
    coordinates = rows_to_lines(originals)
    paths = {s["citation"]: s["heading_path"] for s in originals}
    for s in packet["deliveredSources"]:
        s["authoredHeadingPath"] = paths[s["citation"]]
    packet["reviewerOnlyPublisherProvenance"] = {
        f: {
            "publication": e["publication"],
            "edition": e["edition"],
            "publisher": e["publisher"],
            "verifiedSHA256": e["sha256"],
            "editionLineSupplied": (f, 3) in coordinates,
        }
        for f, e in evidence.sources.items()
    }
    return item, gold, coordinates, packet


def verdict_flags(v):
    return sorted(
        (c["id"], c["factCorrect"], c["supportedUsingVerifiedEdition"], c["supportedByAgentVisibleProvenance"])
        for c in v["claims"]
    ), v["materialExtra"]


def review_one(key, args, evidence, guard):
    item, gold, coords, packet = package(key, args, evidence)
    folder = args.audit / "reviews" / digest(key.encode())[:16]
    decisions = []
    for i, preamble in enumerate(JUDGES, 1):
        if i == 3 and verdict_flags(decisions[0]) == verdict_flags(decisions[1]):
            break
        guard.guard()
        raw, receipt = completion(
            preamble + "\n" + PROMPT + JUDGE_NOTE + "\n" + encode(packet),
            CHECK_SCHEMA,
            folder / f"review-{i}",
            args.audit / "neutral",
        )
        assert receipt["model"] == JUDGE
        ids = {c["id"] for c in gold["claims"]}
        if len(raw["claims"]) != len(ids) or {c["id"] for c in raw["claims"]} != ids:
            raise RuntimeError("Incomplete sensitivity grade")
        adjusted = copy.deepcopy(raw)
        actual = citations(item["answer"])
        invalid = [c for c in actual if not union_valid(c, coords)]
        for v in adjusted["claims"]:
            checked = {ref for s in v["citations"] for ref in citations(s)}
            exempt = any(c["id"] == v["id"] and c.get("abstention") for c in gold["claims"])
            valid = bool(checked or exempt) and all(ref in actual and union_valid(ref, coords) for ref in checked)
            v["supportedUsingVerifiedEdition"] &= bool(valid and v["factCorrect"])
            v["supportedByAgentVisibleProvenance"] &= v["supportedUsingVerifiedEdition"]
        adjusted["materialExtra"] |= bool(invalid)
        adjusted["receipt"] = {
            k: receipt[k] for k in ("inputHash", "outputHash", "eventsHash", "attempt", "model", "usage")
        }
        decisions.append(adjusted)
    chosen = decisions[-1] if len(decisions) == 3 else decisions[0]
    save(
        folder / "final.json",
        {
            "key": key,
            "verifiedEditionPass": all(c["supportedUsingVerifiedEdition"] for c in chosen["claims"])
            and not chosen["materialExtra"],
            "agentVisibleEditionPass": all(c["supportedByAgentVisibleProvenance"] for c in chosen["claims"])
            and not chosen["materialExtra"],
            "factsCorrect": all(c["factCorrect"] for c in chosen["claims"]),
            "adjudicated": len(decisions) == 3,
            "verifiedReviewReceipts": [d["receipt"] for d in decisions],
        },
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["prepare", "review", "publish"])
    for name in ("study", "work", "scorecard", "audit", "output", "quota-state"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    ev = Evidence(args.study)
    plan_file = args.audit / "plan.json"
    if args.stage == "prepare":
        card = load(args.scorecard)
        rows = [audit_row(x, ev, args.work) for x in card["trials"]]
        plan = {"scorecardSHA256": digest(args.scorecard.read_bytes()), "rows": rows, "sample": select(rows)}
        if plan_file.exists() and load(plan_file) != json_compatible(plan):
            raise ValueError("Sensitivity enrollment changed")
        save(plan_file, plan)
    elif args.stage == "review":
        check_login()
        plan = load(plan_file)
        assert plan["scorecardSHA256"] == digest(args.scorecard.read_bytes())
        guard = object.__new__(ContextPilot)
        guard.until = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)
        guard.quota_state = args.quota_state
        guard.work = args.audit
        guard.guard(force=True)
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            list(ex.map(lambda key: review_one(key, args, ev, guard), plan["sample"]))
        guard.guard(force=True)
    else:
        plan = load(plan_file)
        assert plan["scorecardSHA256"] == digest(args.scorecard.read_bytes())
        card = load(args.scorecard)
        rows = plan["rows"]
        checks = {}
        for key in plan["sample"]:
            path = args.audit / "reviews" / digest(key.encode())[:16] / "final.json"
            result = load(path)
            assert result["key"] == key
            checks[key] = {**result, "selectedBecause": plan["sample"][key]}
        summary = {}
        for (m, a), group in itertools.groupby(
            sorted(rows, key=lambda r: (r["model"], r["arm"])), key=lambda r: (r["model"], r["arm"])
        ):
            block = list(group)
            positive = [c for r in block for c in r["claims"].values() if not c["absent"]]
            extra = [c for c in positive if c["requiresEditionFiles"]]
            summary.setdefault(m, {})[a] = {
                "trials": len(block),
                "strictPass": sum(r["strict"] for r in block),
                "allRequestedFactsCorrect": sum(all(c["correct"] for c in r["claims"].values()) for r in block),
                "allRequestedFactsCorrectAndSupported": sum(
                    all(c["correct"] and c["supported"] for c in r["claims"].values()) for r in block
                ),
                "positiveClaims": len(positive),
                "positiveClaimsCorrect": sum(c["correct"] for c in positive),
                "positiveClaimsCorrectAndSupported": sum(c["correct"] and c["supported"] for c in positive),
                "claimsWithRequiredEditionStamp": len(extra),
                "requiredEditionStampsVisible": sum(c["allRequiredEditionStampsVisible"] for c in extra),
                "claimsCitingListedRuleInEachRequiredEdition": sum(
                    c["allRequiredEditionFilesHaveCitedRuleLine"] for c in extra
                ),
                "correctEditionCitedButStampUnseen": sum(c["correctEditionCitedButStampUnseen"] for c in extra),
                "unionReconstructedPass": sum(r["mechanicalUnion"] is True for r in block),
                "unionMissingAdjudicator": sum(r["mechanicalUnion"] is None for r in block),
                "trialsWithSingleRangeInvalidCitations": sum(bool(r["invalidInSingleRange"]) for r in block),
                "trialsWithUnionInvalidCitations": sum(bool(r["invalidInUnion"]) for r in block),
                "citationsRecoveredByUnion": sum(
                    len(r["invalidInSingleRange"]) - len(r["invalidInUnion"]) for r in block
                ),
                "medianAnswerSeconds": round(statistics.median(r["answerSeconds"] for r in block), 2),
                "meanProviderInputTokens": round(statistics.mean(r["answerInputTokens"] for r in block)),
                "searchCalls": sum(1 + r["followups"] for r in block),
            }
        public = {
            "study": "WCA historical edition adaptive comparison",
            "scorecardSHA256": plan["scorecardSHA256"],
            "frozenStudy": card["freeze"],
            "providerReceiptVerification": card["providerReceiptVerification"],
            "originalCoordinateReplay": card["localPublicReplay"],
            "sharedQuota": card["quotaGuard"],
            "pairedComparisons": {m: v["pairedSensitivity"] for m, v in card["byModel"].items()},
            "summary": summary,
            "targetedBlindedRereviews": checks,
            "coordinateAudit": rows,
            "method": "Primary score uses two blind judges and adjudication under the shared single-returned-range "
            "citation rule. The union sensitivity reconstructs the established review choices from original judge "
            "replies, accepts a range only if every original line was visible, and reports any new need for "
            "adjudication. The targeted separate re-review uses authenticated publisher edition identities "
            "and separately assesses which dates the answer model actually saw. It covers every wholly visible "
            "cross-range citation and a small hash-selected source-provenance sample; its results are not a "
            "substitute score for the entire cohort.",
            "azureRequests": 0,
        }
        save(args.output, public)


def json_compatible(value):
    import json

    return json.loads(json.dumps(value))


if __name__ == "__main__":
    main()
