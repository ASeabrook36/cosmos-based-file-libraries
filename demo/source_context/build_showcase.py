"""Build the offline answer comparison and its compact paired metrics from verified scorecards."""

import argparse
import hashlib
import itertools
import json
import random
from collections import Counter
from pathlib import Path
from statistics import mean, median

from openpyxl.utils import get_column_letter

from fli_demo.native_source import load_map, locate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECORDS = ROOT / "records"
OUTPUT = ROOT / "output/source-context-demo.html"

# No verbatim WCA documents are published in this viewer. Its public reproduction recipe is in the research report.
PANELS = [
    ("depth", "Opening a section or checking the register", "Agent chooses depth", "policy-depth", "native-depth"),
    ("guided", "Source navigation suggestions", "Agent chooses depth", "policy-depth", "native-guided-depth"),
    ("earlier-census", "Population across earlier Census editions", "One search", "earlier-census", "earlier-census"),
    ("period-answers", "Box-office dates and reporting periods", "One search", "period-answers", "period-answers"),
    (
        "edition-agents",
        "Agents working across four GSA editions",
        "Native agent session",
        "gsa-editions",
        "local-native-historical-gsa-mcp",
    ),
    ("editions", "Four new GSA workbook editions", "One search", "gsa-editions", "edition-transfer"),
    ("indexed-live", "Automatically find a named row", "Native agent session", "full-library", "indexed-mixed-library"),
    ("full-library", "54 complete files together", "Native agent session", "full-library", "full-library"),
    ("office-live", "Native Office files", "Native agent session", "native-travel", "native-native-travel"),
    (
        "zip-live",
        "ZIPs with competing rates",
        "Native agent session",
        "zip-collisions",
        "local-native-mcp-zip-collisions",
    ),
    (
        "cell-receipts",
        "Citing a worksheet cell",
        "Native agent session",
        "census-holdout",
        "local-native-census-cell-receipts",
    ),
    (
        "cell-citation-choice",
        "Giving the reader a choice of citations",
        "Native agent session",
        "census-holdout",
        "local-native-census-cell-citation-choice",
    ),
    ("cell-live", "Select individual worksheet values", "Native agent session", "census-holdout", "worksheet-cells"),
    ("census", "Census multilevel worksheets", "One search", "census", "census"),
    (
        "receipts",
        "Citing the inputs to a calculation",
        "Native agent session",
        "iana",
        "local-native-iana-result-receipts",
    ),
    ("time-live", "Time-zone releases", "Native agent session", "iana", "local-native-time-computation"),
    ("collisions", "ZIPs with competing rates", "One search", "zip-collisions", "zip-collisions"),
    ("office", "Native Office files", "One search", "native-travel", "table-native-travel"),
    ("rates-live", "Historical rate tables", "Native agent session", "public_rates", "native-public-rates"),
    ("rates", "Historical rate tables", "Controlled agent search", "public_rates", "public-rates"),
    ("main", "Workshop rules", "Controlled agent search", "main", "main"),
    ("confirm", "Field and theatre rules", "Controlled agent search", "confirm", "confirm"),
    ("reserve", "Reserve policy library", "Controlled agent search", "reserve", "reserve"),
    ("mixed", "Three policy libraries", "Controlled agent search", "mixed", "mixed"),
    ("iana", "Time-zone releases", "One search", "iana", "table-iana"),
    ("layout-rates", "Historical rate tables", "Identical evidence", "public_rates", "layout-public-rates"),
    ("layout-confirm", "Field and theatre rules", "Identical evidence", "confirm", "layout-confirm"),
]

LABELS = {
    "plain": "Passage search",
    "context": "Automatic context",
    "local_context": "Titles and columns",
    "nearby": "Nearby lines",
    "governing_context": "Governing editions",
    "row_context": "Passages and table rows",
    "row_first": "Ranked table rows",
    "family": "Exact identifier lookup",
    "family_typed": "Exact lookup with labeled cells",
    "search": "Passage tool only",
    "adaptive": "Optional section and register reads",
    "guided": "Suggested section and register reads",
    "passages": "Passage search",
    "labels": "Passages with source-local labels",
    "library": "Full file-library tools",
    "computation": "Search and time conversion",
    "ordinary": "Manual source citations",
    "receipts": "Time conversion with per-result citations",
    "indexed": "Automatic indexed rows",
    "tabular": "Locality and identifier rows",
    "cell_receipts": "Worksheet values with per-cell citations",
    "grid_context": "Passages with merged headers",
    "worksheet": "Worksheet row and header search",
    "cells": "Selectable worksheet cells",
    "grid_rows": "Exact row and header ranges",
    "grid_paths": "Exact row and column paths",
    "dated_cells": "Values beside their printed years",
    "precise_dates": "Values beside their matching dates or periods",
    "rows": "Ranked rows, compact",
    "compact": "Compact context",
    "raw": "Full source records",
    "first_lines": "First lines",
    "masthead": "Edition masthead",
}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def coordinates(folder, name, lines):
    provenance = folder / "provenance"
    if (provenance / (name + ".json.gz")).exists():
        native = load_map(folder, name)
        if native["kind"] == "worksheet":
            refs = [""] * len(lines)
            for first, last, row, left, right, _, _ in native["ranges"]:
                a, b = get_column_letter(left), get_column_letter(right)
                for n in range(first, last + 1):
                    r = row + n - first
                    refs[n - 1] = f"{native['sheet']} · {a}{r}:{b}{r}"
            return native["file"], refs
        refs = []
        for i in range(1, len(lines) + 1):
            entries = locate(native, i)
            ref = ""
            if entries:
                e = entries[0]
                if "sheet" in e:
                    ref = f"{e['sheet']} · {e['range']}"
                elif e.get("kind") == "paragraph":
                    ref = f"Paragraph {e['paragraph']}"
                elif "row" in e:
                    ref = f"Table {e['table']}, row {e['row']}"
            refs.append(ref)
        return native["file"], refs
    grid = provenance / (name + ".grid.json")
    if grid.exists():
        r = read(grid)
        return r["workbook"], [
            r["worksheet"] + " · " + (", ".join(refs) if refs else "Blank row") for refs in r["cellRanges"]
        ]
    if folder.name == "public_rates":
        r = read(provenance / (Path(name).stem + ".json"))
        col = r["data"]
        labels = {1: r["title"]["cell"], 3: r["header"]["range"]}
        for i in range(col["firstLine"], col["lastLine"] + 1):
            n = col["firstRow"] + i - col["firstLine"]
            labels[i] = f"{col['firstColumn']}{n}:{col['lastColumn']}{n}"
        return r["workbook"], [
            r["worksheet"] + " · " + labels[i] if i in labels else "" for i in range(1, len(lines) + 1)
        ]
    if folder.name == "iana":
        r = read(provenance / "line-map.json")[name]
        return r["release"] + " / " + r["member"], [
            f"Original line {v['start']}"
            if v.get("start") == v.get("end") and "start" in v
            else f"Original lines {v['start']}–{v['end']}"
            if "start" in v
            else ""
            for v in r["lines"]
        ]
    return None, []


def library(folder):
    docs = {}
    for p in sorted((folder / "corpus").glob("*.md")):
        lines = p.read_text().splitlines()
        native, coords = coordinates(folder, p.name, lines)
        docs[p.name] = {"lines": lines, "sha": sha(p), "native": native, "locations": coords}
        assert not coords or len(coords) == len(lines)
    return docs


def normalize(r, question, continuous):
    arm = r.get("arm", r.get("method", r.get("config")))
    grade = r.get("grade", r)
    grade = grade.get("grade", grade)
    # Native continuous-span panels record the rejected single-excerpt spans with their grade.
    review = r.get("review", r.get("grade", {}))
    strict = r.get("singleResultReferencePass", bool(r["pass"] and not review.get("spanning")))
    repeat = r.get("repeat", 1)  # The native time panel has exactly one session per condition.
    adjusted = continuous.get((r["model"], arm, r["id"], repeat))
    if adjusted and "review" in adjusted:
        grade = adjusted["review"]["grade"]
    verdict = adjusted["pass"] if adjusted else r["pass"]
    failure = r.get("attemptStatus") == "provider_or_client_failure" and not r["answer"]
    fallback = "The session ended before returning an answer or a usage receipt." if failure else ""
    if failure:
        assert not verdict
        claims = {c["id"]: {"correct": False, "supported": False, "reason": fallback} for c in question["claims"]}
    else:
        claims = {c["id"]: c for c in grade["claims"]}
    facts = [
        {
            "fact": c["fact"],
            "correct": claims[c["id"]]["correct"],
            "supported": claims[c["id"]]["supported"],
            "reason": claims[c["id"]].get("reason", ""),
        }
        for c in question["claims"]
    ]
    actions = []
    if "actions" in r:
        for a in r["actions"]:
            actions.append(
                {
                    "query": a["arguments"].get("query", ""),
                    "base": a.get("baseCount"),
                    "refs": [s["citation"] for s in a["sources"]],
                }
            )
    elif "calls" in r or "tools" in r:
        for c in r.get("calls", r.get("tools", [])):
            actions.append(
                {
                    "query": c["arguments"].get("query") or json.dumps(c["arguments"], ensure_ascii=False),
                    "base": None,
                    "refs": c.get("sources", c.get("sourceCitations", c.get("originalCitations", []))),
                    "tool": c.get("tool", "search_passages"),
                    "matchCount": c.get(
                        "matchCount", c.get("matchingRows", c.get("exactMatch", {}).get("matchedRows"))
                    ),
                    "newTargetRows": c.get("newTargetRows", []),
                    "rejection": c.get("localRejection"),
                    "cells": c.get("cells", []),
                    "eligibleCellCitations": c.get("eligibleHandles"),
                    "indexed": c.get("indexedRows"),
                    "complete": c.get("complete"),
                    "calculation": c.get("calculation"),
                    "whole": c.get("anchoredSection", {}).get("deliveredWholeAuthoredSection"),
                    "newLines": c.get("newSourceLines"),
                    "hints": c.get("availableUnderGuidance", []) if c.get("hintsShown") else [],
                    "error": c.get("error", False) or "localRejection" in c or "localError" in c or "nativeError" in c,
                }
            )
    else:
        actions = [{"query": question["question"], "base": None, "refs": r["sourceCitations"]}]
    return {
        "id": r["id"],
        "model": r["model"],
        "method": arm,
        "repeat": repeat,
        "answer": r["answer"],
        "rawAnswer": r.get("rawAnswer") if r.get("rawAnswer", r["answer"]) != r["answer"] else None,
        "pass": verdict,
        "rawSupport": r.get("rawPass") if r.get("rawReviewMode") == "independent_unexpanded" else None,
        "selectedCitationCount": len(r["usedReceipts"]) if isinstance(r.get("usedReceipts"), list) else None,
        "strict": strict,
        "facts": facts,
        "reason": grade.get("reason", r.get("gradeReason", fallback)),
        "failure": fallback,
        "actions": actions,
        "seconds": r.get("wallSeconds", r.get("elapsedSeconds", r.get("seconds"))),
        "usage": r["usage"],
        "visibleTokens": r.get("visiblePacketTokens"),
        "factPass": all(x["correct"] for x in facts),
        "extra": grade.get("materialExtra", False),
    }


def metrics(rows):
    n = len(rows)
    usage = Counter()
    for r in rows:
        usage.update(r["usage"])
    usage_n = sum("input_tokens" in r["usage"] for r in rows)
    return {
        "n": n,
        "usageN": usage_n,
        "pass": sum(r["pass"] for r in rows),
        "strict": sum(r["strict"] for r in rows),
        "facts": sum(r["factPass"] for r in rows),
        "seconds": round(median(r["seconds"] for r in rows), 2),
        "calls": round(mean(len(r["actions"]) for r in rows), 2),
        "input": round(usage["input_tokens"] / usage_n) if usage_n else None,
        "uncached": round((usage["input_tokens"] - usage.get("cached_input_tokens", 0)) / usage_n) if usage_n else None,
        "output": round(usage["output_tokens"] / usage_n) if usage_n else None,
        "packetTokens": round(mean(r["visibleTokens"] for r in rows))
        if all(r["visibleTokens"] is not None for r in rows)
        else None,
    }


def paired(rows, left, right):
    by = {}
    for r in rows:
        if r["method"] in {left, right}:
            by.setdefault(r["id"], {}).setdefault(r["method"], []).append(r["pass"])
    deltas = [mean(v[right]) - mean(v[left]) for v in by.values()]
    assert all(len(v[left]) == len(v[right]) for v in by.values())
    rng = random.Random(811903)
    simulations = sorted(sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(4000))
    return {
        "questions": len(deltas),
        "favoredRight": sum(d > 0 for d in deltas),
        "favoredLeft": sum(d < 0 for d in deltas),
        "ties": deltas.count(0),
        "points": round(100 * mean(deltas), 1),
        "interval": [round(100 * simulations[idx], 1) for idx in (99, 3899)],
    }


def source_set(cohort, freeze, libraries, complete, editions):
    if cohort in ("earlier-census", "period-answers"):
        folder = HERE / ("period_transfer" if cohort == "period-answers" else "public_census/earlier_editions")
        docs = library(folder)
        assert {key: doc["sha"] for key, doc in docs.items()} == freeze["manifest"]["documents"]
        libraries[cohort] = docs
        return {q["id"]: q for q in read(folder / "evaluation/gold.json")}
    if cohort == "gsa-editions":
        docs = libraries.get(cohort) or library(editions)
        assert {key: file["sha"] for key, file in docs.items()} == freeze["manifest"]["documents"]
        libraries[cohort] = docs
        return {q["id"]: q for q in read(HERE / "public_rates/edition_transfer/evaluation/gold.json")}
    if cohort == "census-holdout":
        docs = libraries.get("census") or library(HERE / "libraries/census")
        assert {key: d["sha"] for key, d in docs.items()} == freeze["manifest"]["documents"]
        libraries[cohort] = docs
        return {q["id"]: q for q in read(HERE / "public_census/holdout/evaluation/gold.json")}
    if cohort == "policy-depth":
        docs, gold = {}, {}
        for member, selection in freeze["selection"]["cohorts"].items():
            folder = HERE / "libraries" / member
            sources = libraries.get(member) or library(folder)
            assert {n: v["sha"] for n, v in sources.items()} == selection["manifest"]["documents"]
            assert not set(sources).intersection(docs)
            docs.update(sources)
            ids = {v["id"] for v in selection["selected"]}
            gold.update({q["id"]: q for q in read(folder / "evaluation/gold.json") if q["id"] in ids})
        libraries[cohort] = docs
        return gold
    if cohort == "full-library":
        docs = libraries.get(cohort) or library(complete)
        assert {n: v["sha"] for n, v in docs.items()} == freeze["documents"]
        libraries[cohort] = docs
        gold = {}
        for key, spec in freeze["selection"].items():
            study_folder = {
                "gsa-new": HERE / "public_rates/full_file_holdout",
                "census-holdout": HERE / "public_census/holdout",
            }.get(spec["cohort"], HERE / "libraries" / spec["cohort"])
            gold[key] = next(q for q in read(study_folder / "evaluation/gold.json") if q["id"] == spec["id"])
            assert gold[key]["question"] == spec["question"]
        return gold
    folder = HERE / "libraries" / cohort if cohort != "public_rates" else HERE / cohort
    if cohort not in libraries:
        libraries[cohort] = library(folder)
    actual = {d: v["sha"] for d, v in libraries[cohort].items()}
    manifest = freeze["manifest"] if "manifest" in freeze else freeze["corpusManifest"]
    assert actual == manifest["documents"]
    return {q["id"]: q for q in read(folder / "evaluation/gold.json")}


def build(partial, complete, editions=None):
    libraries = {}
    panels = []
    missing = []
    for key, name, mode, cohort, record in PANELS:
        prefix = record if record.startswith("local-") else "local-context-" + record
        filename = RECORDS / (prefix + "-20261203.json")
        if not filename.is_file():
            missing.append(filename.name)
            continue
        raw = read(filename)
        if cohort == "full-library" and not complete:
            missing.append("Reconstructed --complete-library for the 54-file panel")
            continue
        if cohort == "gsa-editions" and not editions:
            missing.append("Reconstructed --edition-library for the four government workbooks")
            continue
        gold = source_set(cohort, raw["freeze"], libraries, complete, editions)
        alternate = RECORDS / (prefix + "-contiguous-20261203.json")
        corrected = {}
        if alternate.exists():
            audit = read(alternate)
            assert audit["primarySHA256"] == sha(filename)
            corrected = {(r["model"], r["arm"], r["id"], r["repeat"]): r for r in audit["trials"]}
        trials = [normalize(r, gold[r["id"]], corrected) for r in raw["trials"]]
        if key == "period-answers":
            physical = read(RECORDS / "local-context-period-citation-sensitivity-20261203.json")
            assert physical["originalGradeRecordSHA256"] == sha(filename)
            cases = {(r["method"], r["id"]): r for r in physical["trials"]}
            for trial in trials:
                result = cases[trial["method"], trial["id"]]
                assert result["originalFullySupported"] == trial["pass"]
                trial["missingPhysicalLines"] = result["missingRequiredLines"]
        shorthand = RECORDS / (prefix + "-shorthand-20261203.json")
        if shorthand.is_file():
            checked = read(shorthand)
            assert checked["primarySHA256"] == sha(filename)
            outcomes = {(r["model"], r["method"], r["id"], r["repeat"]): r for r in checked["trials"]}
            for trial in trials:
                comparison = outcomes[trial["model"], trial["method"], trial["id"], trial["repeat"]]
                if "expandedKey" in comparison:
                    trial["shorthandCheck"] = [comparison["rawRescored"], comparison["expanded"]]
        if key in ("editions", "earlier-census", "period-answers"):
            transfer = RECORDS / (prefix + "-evidence-20261203.json")
            if transfer.exists():
                evidence = read(transfer)
                assert evidence["scorecardSHA256"] == sha(filename)
                for trial in trials:
                    details = evidence["questionPackets"][trial["id"]][trial["method"]]
                    action = trial["actions"][0]
                    assert action["refs"] == details["citations"]
                    action["newFacts"] = [
                        c["fact"]
                        for c in gold[trial["id"]]["claims"]
                        if details["positiveClaims"].get(c["id"], {}).get("visible")
                    ]
                    action["cells"] = [
                        {
                            "workbook": v["source"].split(":L")[0],
                            "cell": v["cell"],
                            "row": v["rowLabel"],
                            "headers": v["printedHeaders"],
                            "value": v["value"],
                        }
                        for v in details["boundValues"]
                    ]
        if cohort == "full-library":
            extra = RECORDS / (prefix + "-evidence-20261203.json")
            if extra.is_file():
                audit = read(extra)
                assert audit["primarySHA256"] == sha(filename)
                evidence = {(r["model"], r["method"], r["id"]): r for r in audit["trials"]}
                for trial in trials:
                    details = evidence[trial["model"], trial["method"], trial["id"]]
                    facts = {c["id"]: c["fact"] for c in gold[trial["id"]]["claims"]}
                    for a, audited in zip(trial["actions"], details["calls"], strict=True):
                        assert a["tool"] == audited["tool"]
                        a["newLines"] = audited["newSourceLines"]
                        a["newFacts"] = [facts[item] for item in audited["newlyCompleteClaims"]]
        order = (
            "plain",
            "search",
            "adaptive",
            "guided",
            "passages",
            "labels",
            "library",
            "indexed",
            "tabular",
            "worksheet",
            "cells",
            "raw",
            "nearby",
            "local_context",
            "context",
            "governing_context",
            "row_context",
            "row_first",
            "rows",
            "compact",
            "family",
            "family_typed",
            "grid_context",
            "grid_rows",
            "grid_paths",
            "dated_cells",
            "precise_dates",
            "computation",
            "ordinary",
            "receipts",
            "cell_receipts",
        )
        methods = sorted({t["method"] for t in trials}, key=lambda m: (order.index(m) if m in order else len(order), m))
        models = list(dict.fromkeys(t["model"] for t in trials))
        by = {}
        pairs = {}
        for m in models:
            sub = [r for r in trials if r["model"] == m]
            by[m] = {a: metrics([t for t in sub if t["method"] == a]) for a in methods}
            pairs[m] = {f"{a}|{b}": paired(sub, a, b) for a, b in itertools.combinations(methods, 2)}
        panels.append(
            {
                "key": key,
                "title": name,
                "mode": mode,
                "cohort": cohort,
                "record": filename.name,
                "sha": sha(filename),
                "continuous": bool(corrected) or cohort in ("policy-depth", "full-library", "census-holdout"),
                "models": models,
                "methods": methods,
                "scores": by,
                "pairs": pairs,
                "questions": {q: {"text": v["question"], "category": v["category"]} for q, v in gold.items()},
                "trials": trials,
            }
        )
    if missing and not partial:
        raise ValueError("Missing sealed result files: " + ", ".join(missing))
    payload = {"panels": panels, "libraries": libraries, "methods": LABELS}
    packed = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "comparison.html").read_text()
    OUTPUT.parent.mkdir(exist_ok=True)
    page = template.replace("INLINE_STYLE_HERE", (HERE / "comparison.css").read_text())
    page = page.replace("INLINE_SCRIPT_HERE", (HERE / "comparison.js").read_text())
    OUTPUT.write_text(page.replace("STUDY_RECORD_HERE", packed))
    sums = {
        p["key"]: {k: p[k] for k in ("title", "mode", "cohort", "record", "sha", "scores", "pairs", "continuous")}
        for p in panels
    }
    dest = RECORDS / "local-source-context-comparison-20261203.json"
    dest.write_text(
        json.dumps(
            {"studies": sums, "bootstrap": "4000 fixed-seed draws, clustered by question", "azureSpendUSD": 0}, indent=2
        )
        + "\n"
    )
    print(f"{len(panels)} panels, {sum(len(p['trials']) for p in panels)} answers; missing {len(missing)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--partial", action="store_true", help="Preview completed panels while other sealed runs finish")
    ap.add_argument("--complete-library", type=Path, help="Reconstructed 54-document library for the full-scale panel")
    ap.add_argument("--edition-library", type=Path, help="Reconstructed historical four-workbook library")
    args = ap.parse_args()
    build(args.partial, args.complete_library, args.edition_library)
