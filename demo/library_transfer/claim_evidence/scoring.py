"""Exact, alternative-preserving FEVEROUS source exposure independent of the index and renderer.

The original release defines content and per-element context at https://fever.ai/dataset/feverous.html.
The evidence-retrieval convention is described at https://fever.ai/2021/task.html. This module measures
evidence visible within an opening; it does not assign a claim label or compute the competition score.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Set
from statistics import mean

LABELS = {"SUPPORTS", "REFUTES", "NOT ENOUGH INFO"}
COSTS = ("sourceTokens", "modelVisibleTokens", "sourceChars", "retrievalMs")
CONTEXT_TYPES = ("title", "section", "header_cell", "other")
SUFFIX = re.compile(r"_(title|section|header_cell)(?:_\d+)*$")
CONTENT_SUFFIX = re.compile(r"_(sentence|header_cell|cell|table_caption|item)(?:_\d+)+$")


def ids(values, field):
    if isinstance(values, (str, bytes, Mapping)) or values is None:
        raise ValueError(f"{field} must contain complete original identifiers")
    result = values if isinstance(values, Set) else set(values)
    if not all(isinstance(x, str) and x for x in result):
        raise ValueError(f"{field} contains an empty or non-string identifier")
    return result


def context_type(element):
    match = SUFFIX.search(element)
    return match[1] if match else "other"


def content_type(element):
    match = CONTENT_SUFFIX.search(element)
    return match[1] if match else "other"


def targets(claim):
    if claim.get("label") not in LABELS:
        raise ValueError("Missing or unrecognized FEVEROUS label; omit release metadata rows before scoring")
    sets = claim["evidence"]
    if isinstance(sets, (dict, str, bytes)):
        raise ValueError("Native FEVEROUS evidence must be a list of alternatives")
    result = []
    for n, alt in enumerate(sets):
        content = ids(alt["content"], "content")
        contexts = alt["context"]
        if not isinstance(contexts, dict) or set(contexts) != content:
            raise ValueError("Each native content item must have an explicit context list")
        if not content:
            continue
        by_item = {i: set(ids(contexts[i], "context")) for i in content}
        result.append((n, set(content), by_item))
    return result


def _assess(claim, visible, available, partial):
    # available can be the same very large read-only corpus inventory for every claim and arm.
    if not visible <= available:
        raise ValueError(f"Some visible identifiers are absent from available: {sorted(visible - available)[:3]}")
    if partial is not None and (partial & visible or not partial <= available):
        raise ValueError("Partial identifiers must be clipped, available elements distinct from fully visible ones")
    alternatives = []
    for i, content, by_item in targets(claim):
        supplemental = set().union(*by_item.values())
        required = content | supplemental
        by_type = {}
        for kind in CONTEXT_TYPES:
            of_type = {v for v in supplemental if context_type(v) == kind}
            by_type[kind] = {
                "required": len(of_type),
                "visible": len(of_type & visible),
                "available": len(of_type & available),
                "contentAndTypeComplete": content | of_type <= visible,
            }
        alternatives.append(
            {
                "index": i,
                "contentTypes": sorted({content_type(e) for e in content}),
                "contentRequired": len(content),
                "contentVisible": len(content & visible),
                "contentAvailable": len(content & available),
                "contentComplete": content <= visible,
                "contentRecoverable": content <= available,
                "contextRequired": len(supplemental),
                "contextVisible": len(supplemental & visible),
                "contextAvailable": len(supplemental & available),
                "contextByType": by_type,
                "fullRequired": len(required),
                "fullVisible": len(required & visible),
                "fullAvailable": len(required & available),
                "withContextComplete": required <= visible,
                "withContextRecoverable": required <= available,
                "contentFraction": len(content & visible) / len(content),
                "withContextFraction": len(required & visible) / len(required),
                "interpretableContentFraction": sum(
                    item in visible and pointers <= visible for item, pointers in by_item.items()
                )
                / len(content),
                "missingContent": sorted(content - visible),
                "missingContext": sorted(supplemental - visible),
                "absentFromCorpus": sorted(required - available),
                "clippedContent": None if partial is None else sorted(content & partial),
                "clippedContext": None if partial is None else sorted(supplemental & partial),
            }
        )

    # An empty annotation cannot turn an arbitrary opening into a vacuously complete answer.
    def any_alternative(key):
        return any(a[key] for a in alternatives) if alternatives else None

    def best_fraction(key):
        return max((a[key] for a in alternatives), default=None)

    return {
        "label": claim["label"],
        "nei": claim["label"] == "NOT ENOUGH INFO",
        "hasAnnotatedEvidence": bool(alternatives),
        "allContentTypes": sorted({kind for a in alternatives for kind in a["contentTypes"]}),
        "alternativeCount": len(alternatives),
        "emptyAlternativeCount": len(claim["evidence"]) - len(alternatives),
        "contentComplete": any_alternative("contentComplete"),
        "withContextComplete": any_alternative("withContextComplete"),
        "contentRecoverable": any_alternative("contentRecoverable"),
        "withContextRecoverable": any_alternative("withContextRecoverable"),
        "contentMatchingAlternatives": [a["index"] for a in alternatives if a["contentComplete"]],
        "contextMatchingAlternatives": [a["index"] for a in alternatives if a["withContextComplete"]],
        "bestContentFraction": best_fraction("contentFraction"),
        "bestWithContextFraction": best_fraction("withContextFraction"),
        "bestInterpretableContentFraction": best_fraction("interpretableContentFraction"),
        "visibleElementCount": len(visible),
        "partialElementCount": len(partial) if partial is not None else None,
        "availableElementCount": len(available),
        "alternatives": alternatives,
    }


def assess(claim, visible, available, *, partial=None):
    """Score one literal opening versus the unmodified native claim. Unannotated exposure is None.

    Supply a set/frozenset of corpus identifiers for repeated comparisons to avoid constructing the
    inventory anew. Only original elements shown in full can enter visible; cropped elements can
    optionally be named in partial for diagnostics. Text fragments and renderer aliases must be
    validated before this call. The per-element context measure never borrows from another alternative.
    """
    shown = ids(visible, "visible")
    corpus = available if isinstance(available, Set) else ids(available, "available")
    clipped = None if partial is None else ids(partial, "partial")
    return _assess(claim, shown, corpus, clipped)


def summarize(rows):
    indexed = [s for s in rows if s["assessment"]["hasAnnotatedEvidence"]]
    summary = {"claims": len(rows), "annotatedEvidence": len(indexed), "nei": sum(s["assessment"]["nei"] for s in rows)}
    for metric, ceiling in (
        ("contentComplete", "contentRecoverable"),
        ("withContextComplete", "withContextRecoverable"),
    ):
        scored = [s["assessment"] for s in indexed]
        reachable = [s for s in scored if s[ceiling]]
        summary[metric] = dict(
            successes=sum(s[metric] for s in scored),
            denominator=len(scored),
            corpusRecoverable=len(reachable),
            successesOnRecoverable=sum(s[metric] for s in reachable),
        )
    for name in ("bestContentFraction", "bestWithContextFraction", "bestInterpretableContentFraction"):
        summary[name] = mean(s["assessment"][name] for s in indexed) if indexed else None
    summary["resources"] = {}
    for name in COSTS:
        values = [s["costs"][name] for s in rows if name in s["costs"]]
        if values:
            summary["resources"][name] = dict(n=len(values), mean=mean(values))
    summary["visibility"] = {
        k: dict(n=len(v), mean=mean(v))
        for k in ("visibleElementCount", "partialElementCount", "availableElementCount")
        if (v := [s["assessment"][k] for s in rows if s["assessment"][k] is not None])
    }
    return summary


def aggregate(rows):
    """Join {id,panel,claim,cluster,condition:{method:visible},available} across a paired test.

    Each condition may alternatively be {visible,partial,sourceTokens,modelVisibleTokens,sourceChars,
    retrievalMs}. Named costs are carried as measured, with their coverage counts retained.
    """
    cases = []
    groups = defaultdict(lambda: defaultdict(list))
    seen = set()
    methods = None
    for r in rows:
        key = (r["panel"], r["id"])
        if key in seen or not r["condition"]:
            raise ValueError(f"Duplicate case or empty reader comparison: {key}")
        seen.add(key)
        this_methods = set(r["condition"])
        if methods is None:
            methods = this_methods
        if this_methods != methods:
            raise ValueError(f"Conditions differ across paired cases: {key}")
        inventory = r["available"] if isinstance(r["available"], Set) else ids(r["available"], "available")
        for method, packet in r["condition"].items():
            data = packet if isinstance(packet, Mapping) else {"visible": packet}
            costs = {k: data[k] for k in COSTS if k in data}
            if any(
                not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v < float("inf")
                for v in costs.values()
            ):
                raise ValueError(f"Invalid resource measurement for {key}, {method}")
            result = assess(r["claim"], data["visible"], inventory, partial=data.get("partial"))
            cohort_name = r.get("cohort", r["claim"].get("cohort", "unspecified"))
            entry = dict(
                id=r["id"],
                panel=r["panel"],
                cluster=r["cluster"],
                cohort=cohort_name,
                method=method,
                costs=costs,
                assessment=result,
            )
            cases.append(entry)
            slices = ["all", "panel/" + str(r["panel"]), "label/" + r["claim"]["label"], "cohort/" + cohort_name]
            if r["claim"].get("challenge"):
                slices.append("challenge/" + r["claim"]["challenge"])
            for cohort in slices:
                groups[cohort][method].append(entry)
    return dict(
        claims=len(seen),
        conditions=sorted(methods or ()),
        labels=dict(Counter(s["assessment"]["label"] for s in cases if s["method"] == min(methods))),
        summary={g: {m: summarize(z) for m, z in v.items()} for g, v in groups.items()},
        cases=cases,
    )
