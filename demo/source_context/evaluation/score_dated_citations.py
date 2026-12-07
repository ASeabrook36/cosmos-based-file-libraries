"""Replay the original coordinates covered by each explicitly cited line or sealed cell citation."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import median

from openpyxl.utils import range_boundaries

from fli_demo.cell_citation_lookup import issued_cell_spans
from fli_demo.citation_shorthand import expand_same_file
from fli_demo.cited_worksheet_dates_mcp import CitedWorksheetDatesServer
from fli_demo.precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from fli_demo.worksheet_cell_receipts import ADDRESS, TAG_LIKE, anchors, handle

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "demo/source_context/cell_citation_transfer"
RECORD = ROOT / "records/local-context-cell-citation-transfer-20261204.json"
SUMMARY = ROOT / "records/local-context-cell-citation-coverage-20261204.json"
SPELLING = ROOT / "records/local-context-cell-citation-transfer-spelling-20261204.json"
SPELLING_SUMMARY = ROOT / "records/local-context-cell-citation-coverage-spelling-20261204.json"
LINE = re.compile(r"(?<![\w.%+-])([\w.%+-]+\.md):L(\d+)(?:[-–]L?(\d+))?(?![\w–-])")


def load(path):
    return json.loads(path.read_text())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def verify_frozen_inputs(record):
    frozen = {k: record[k] for k in ("files", "schedule", "questions", "packets", "resolutions", "protocol")}
    assert sha(canonical(frozen)) == record["freezeSHA256"]
    assert all(sha((ROOT / f).read_bytes()) == h for f, h in frozen["files"].items())
    for q in record["questions"]:
        key = q["id"]
        current = PreciseWorksheetLibrary(STUDY / "corpus")
        combined = CitedWorksheetDatesServer(STUDY / "corpus", originals=STUDY / "originals")
        try:
            a = current.search(q["question"])
            b = combined.call("search_passages", {"query": q["question"]})
            assert a == record["packets"]["current"][key] and b == record["packets"]["combined"][key]
            tags = {}
            for source in b["sources"]:
                for item in source.get("valuesUnderRequestedDates", []):
                    if tag := item.pop("citation", None):
                        tags[tag] = combined.call("resolve_cell_citation", {"citation": tag})
            assert b == a and tags == record["resolutions"][key]
        finally:
            current.db.close()
            combined.library.db.close()


class Edition:
    def __init__(self, study):
        self.keys = load(study / "evaluation/physical-targets.json")
        self.alternatives = load(study / "evaluation/endpoint-alternatives.json")["claims"]
        self.grids = {}
        self.text = {}
        for doc, rev in self.keys["documents"].items():
            body = (study / "corpus" / doc).read_bytes()
            profile = load(study / "provenance" / (doc + ".grid.json"))
            name = profile["workbook"]
            assert sha(body) == rev == profile["sourceSHA256"]
            assert sha((study / "originals" / name).read_bytes()) == profile["workbookSHA256"]
            assert self.keys["sourceSHA256"][name] == profile["workbookSHA256"]
            self.text[doc] = body.decode().splitlines()
            self.grids[doc] = profile

    def delivered(self, packet):
        opened = {}
        offered = {}
        for src in packet["sources"]:
            doc, start, end = src["document"], src["start_line"], src["end_line"]
            assert src["source_sha256"] == self.keys["documents"][doc]
            assert 1 <= start <= end <= len(self.text[doc])
            lines = self.text[doc][start - 1 : end]
            assert src["text"].splitlines() == lines
            for n, line in enumerate(lines, start):
                opened[doc, n] = {(doc, ref, val) for ref, val in anchors(line)}
            for hint in src.get("valuesUnderRequestedDates", []):
                if tag := hint.get("citation"):
                    offered[tag] = (doc, hint)
        return opened, offered

    def verified_tokens(self, opened, offered, resolutions):
        assert set(offered) == set(resolutions)
        result = {}
        for tag, (doc, hint) in offered.items():
            proof = resolutions[tag]
            grid = self.grids[doc]
            assert proof["document"] == doc and proof["citation"] == tag
            assert all(proof[k] == grid[k] for k in ("workbook", "worksheet", "sourceSHA256", "workbookSHA256"))
            assert tag == "[" + handle({k: v for k, v in proof.items() if k not in ("references", "citation")}) + "]"
            ref, val = proof["cell"]
            column, row = ADDRESS.fullmatch(ref).groups()
            assert (ref, val) == (hint["cell"], hint["value"])
            assert proof["row"] == [grid["keyColumn"] + row, grid["rowLabels"][row]]
            assert [k for k, _ in proof["headers"]] == grid["columnPaths"][column] == hint["headerCells"]
            assert [v for _, v in proof["headers"]] == hint["printedHeaders"]
            scope = {(doc, a, v) for a, v in [proof["cell"], proof["row"], *proof["headers"]]}
            for _, a, v in scope:
                n = range_boundaries(a)[1]
                assert (doc, a, v) in opened[doc, n]
            result[tag] = scope
        return result


def from_line(ref, opened):
    m = LINE.fullmatch(ref)
    if not m:
        return None
    doc, a, b = m.groups()
    start, stop = int(a), int(b or a)
    if not (1 <= start <= stop and stop - start < len(opened)):
        return None
    if any((doc, n) not in opened for n in range(start, stop + 1)):
        return None
    return set().union(*(opened[doc, n] for n in range(start, stop + 1)))


def requirements(doc, claim):
    cells = [(doc, h["anchor"], h["text"]) for h in claim["headers"]]
    if "cell" in claim:
        cells += [(doc, claim["cell"], claim["value"]), (doc, claim["rowLabel"]["anchor"], claim["rowLabel"]["text"])]
    return set(cells)


def path_used(paths, evidence):
    return next((name for name, needed in paths if needed <= evidence), None)


def evaluate(trial, target, alternative, opened, tokens):
    raw = expand_same_file(trial["answer"])
    refs = {m[0] for rx in (LINE, TAG_LIKE) for m in rx.finditer(raw)}
    locators = {item["locator"] for item in trial["citations"].values()}
    assert refs == locators, (refs - locators, locators - refs)
    evidence_by_label, line_labels, invalid = {}, set(), set()
    for label, item in trial["citations"].items():
        locator = item["locator"]
        if locator in tokens:
            evidence = tokens[locator]
        else:
            evidence = from_line(locator, opened)
            if evidence is not None:
                line_labels.add(label)
        if evidence is None:
            invalid.add(locator)
        assert (item["evidence"] is None) == (evidence is None)
        evidence_by_label[label] = evidence or set()
    assert invalid == set(trial["invalidCitations"])

    def union(labels):
        return set().union(*(evidence_by_label[label] for label in labels))

    doc = target["document"]
    grades = {c["id"]: c for c in trial["grade"]["claims"]}
    assert set(grades) == {c["id"] for c in target["claims"]}
    checks = []
    for c in target["claims"]:
        cid = c["id"]
        paths = [("header inventory" if "absentDate" in c else "printed cell", requirements(doc, c))]
        if alt := alternative.get(cid):
            assert (alt["document"], alt["sheet"], alt["changeCell"], alt["changeValue"]) == (
                doc,
                target["sheet"],
                c["cell"],
                c["value"],
            )
            paths.append(("both endpoints", requirements(doc, alt["start"]) | requirements(doc, alt["end"])))
        labels = set(grades[cid]["citations"]) if grades[cid]["supported"] else set()
        assert labels <= evidence_by_label.keys()
        checks.append(
            {
                "claim": cid,
                "citedInAnswer": path_used(paths, union(evidence_by_label)),
                "attachedToClaim": path_used(paths, union(labels)),
                "attachedLinesOnly": path_used(paths, union(labels & line_labels)),
            }
        )
    supported = trial["pass"] and not invalid and all(c["attachedToClaim"] for c in checks)
    lines_only = trial["pass"] and not invalid and all(c["attachedLinesOnly"] for c in checks)
    assert (not lines_only) or supported
    return {
        "id": trial["id"],
        "method": trial["method"],
        "model": trial["model"],
        "fullySupported": bool(supported),
        "sameAnswerLinesOnly": bool(lines_only),
        "physicallyComplete": not invalid and all(c["citedInAnswer"] for c in checks),
        "allFactsCorrect": all(c["correct"] for c in grades.values()),
        "materialExtra": trial["grade"]["materialExtra"],
        "blindPass": trial["pass"],
        "usedTokens": sorted(locators & tokens.keys()),
        "invalid": sorted(invalid),
        "claims": checks,
    }


def score(record, edition):
    rows, by_arm, packets = [], defaultdict(list), {}
    trials = record["trials"]
    expected = {
        (model, method, key)
        for model in record["protocol"]["models"]
        for method in ("current", "combined")
        for key in edition.keys["questions"]
    }
    assert len(trials) == len(expected) and {(t["model"], t["method"], t["id"]) for t in trials} == expected
    for t in trials:
        method, key = t["method"], t["id"]
        packet = record["packets"][method][key]
        assert sha(canonical(packet)) == t["packetSHA256"]
        if (method, key) not in packets:
            opened, offered = edition.delivered(packet)
            resolutions = record["resolutions"][key] if method == "combined" else {}
            packets[method, key] = opened, edition.verified_tokens(opened, offered, resolutions)
        row = evaluate(t, edition.keys["questions"][key], edition.alternatives, *packets[method, key])
        rows.append(row)
        by_arm[t["model"], method].append((row, t))

    summary = {}
    single_value_questions = {
        q for q, key in edition.keys["questions"].items() if len(key["claims"]) == 1 and "cell" in key["claims"][0]
    }
    for model in record["protocol"]["models"]:
        summary[model] = group = {}
        for method in ("current", "combined"):
            pairs = by_arm[model, method]
            group[method] = {
                "n": len(pairs),
                **{
                    k: sum(bool(row[k]) for row, _ in pairs)
                    for k in (
                        "fullySupported",
                        "physicallyComplete",
                        "allFactsCorrect",
                        "blindPass",
                        "materialExtra",
                        "sameAnswerLinesOnly",
                        "usedTokens",
                        "invalid",
                    )
                },
                "answerInputTokens": sum(t["usage"]["input_tokens"] for _, t in pairs),
                "answerOutputTokens": sum(t["usage"]["output_tokens"] for _, t in pairs),
                "singleValueAnswersWithOneLocator": sum(
                    len(t["citations"]) == 1 for _, t in pairs if t["id"] in single_value_questions
                ),
                "medianAnswerSeconds": median(t["seconds"] for _, t in pairs),
            }
        passed = {
            method: {r["id"] for r, _ in by_arm[model, method] if r["fullySupported"]}
            for method in ("current", "combined")
        }
        a, b = passed["current"], passed["combined"]
        group["gains"], group["losses"] = sorted(b - a), sorted(a - b)
        group["bothPass"], group["bothFail"] = sorted(a & b), sorted(set(edition.keys["questions"]) - (a | b))
    return {
        "freezeSHA256": record["freezeSHA256"],
        "coordinateScorerSHA256": sha(Path(__file__).read_bytes()),
        "summary": summary,
        "answers": rows,
    }


def spelling_view(record, supplement):
    """Build a coverage-only view. The raw words and all originally attached source IDs remain on disk."""
    assert sha(canonical(record)) == supplement["primarySHA256"]
    assert all(sha((ROOT / file).read_bytes()) == rev for file, rev in supplement["files"].items())
    field = ("id", "model", "method")
    replacements = {tuple(t[k] for k in field): t for t in supplement["trials"]}
    assert len(replacements) == len(supplement["trials"])
    all_trials = []
    for original in record["trials"]:
        job = tuple(original[k] for k in field)
        patched = replacements.pop(job, None)
        if patched is None:
            all_trials.append(original)
            continue
        assert patched["answer"] == original["answer"] and patched["receipt"] == original["receipt"]
        assert patched["primaryGrade"] == original["grade"] and patched["method"] == "combined"
        raw = original["answer"]
        tokens = record["resolutions"][original["id"]]
        expected = [
            {"start": a, "end": b, "literal": raw[a:b], "canonicalCitation": tag}
            for a, b, tag in issued_cell_spans(raw, tokens)
            if not (a and raw[a - 1 : b + 1] == tag)
        ]
        assert expected == patched["recoveredSpans"]
        checked = deepcopy(patched)
        for span in reversed(expected):
            a, b = span["start"], span["end"]
            raw = raw[:a] + span["canonicalCitation"] + raw[b:]
        checked["answer"] = raw
        for c in checked["citations"].values():
            if tag := c.get("canonicalCitation"):
                assert any(s["literal"] == c["locator"] and s["canonicalCitation"] == tag for s in expected)
                c["locator"] = tag
        all_trials.append(checked)
    assert not replacements
    return {**record, "trials": all_trials}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, default=RECORD)
    parser.add_argument("--write", action="store_true", help="Write the compact public scorecard, otherwise verify it")
    parser.add_argument("--spelling", action="store_true", help="Replay the separately reviewed punctuation repair")
    args = parser.parse_args()
    record = load(args.record)
    verify_frozen_inputs(record)
    out = SUMMARY
    if args.spelling:
        supplement = load(SPELLING)
        record = spelling_view(record, supplement)
        out = SPELLING_SUMMARY
    result = score(record, Edition(STUDY))
    if args.spelling:
        result["sensitivityFreezeSHA256"] = supplement["sensitivityFreezeSHA256"]
    if args.write:
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        assert load(out) == result
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
