"""Measure whether final answers cite the original directory lines supplying each applicable target fact."""

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

from demo.inline_reference.assess import paths
from demo.inline_reference.evaluate import ARMS, ROOT
from demo.structure_visibility.score_trial import canonical, digest, load

OUTPUT = ROOT / "records/local-inline-reference-citations-20261204.json"
RULE = (
    "A target fact has at least one sufficient gold alternative situated wholly within the applicable resolved "
    "entries in the author's route ledger. Credit the fact when the union of valid original line citations in the "
    "answer covers every line of one such alternative in the right documents. Match a filename or a unique H1 "
    "title, case-insensitively. A title, code or file without line coordinates is only a mention. This is citation "
    "coverage over the whole answer; it does not grade claim-to-sentence placement, or prove that every other "
    "citation in the answer is correct."
)
NUMBER = r"[1-9]\d{0,5}"
RANGE = rf"(?:L\s*)?({NUMBER})(?:\s*(?:[-–—]|\bto\b)\s*(?:L\s*)?({NUMBER}))?(?![\w])"
RANGE_RE = re.compile(RANGE, re.I)
MORE = re.compile(r"\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)(?:lines?\s+)?", re.I)
LOCATOR = re.compile(
    r"^[ \t\]\[()‘’“”'\",:;#§|–—-]*"
    r"(?:(?:(?:entry|code|section|route)\s+)?(?!L\s*\d)[A-Z]{1,6}[-/]?\d+[A-Z]?\b[ \t\]\[()‘’“”'\",:;#§|–—-]*)?"
    r"(?:(?:lines?|ll?\.)\s*|(?=L\s*\d)|[:#]\s*(?=\d))",
    re.I,
)
BEFORE = re.compile(rf"\b(?:lines?|ll?\.)\s+{RANGE}\s+(?:of|in)\s+(?:the\s+)?$", re.I)
FILENAME = re.compile(r"(?<![\w.-])[\w-]+\.md\b", re.I)
KNOWN_HANDLE = re.compile(r"\b(?:P\d{4}|S\d{3}|D\d{2})\b")


def line_pairs(span):
    return {(span["document"], n) for n in range(span["start_line"], span["end_line"] + 1)}


def read_key(fixture):
    sources = {p.name: p.read_text().splitlines() for p in (fixture / "corpus").glob("*.md")}
    ledger = load(fixture / "evaluation/routes.json")
    routes = {link["id"]: link for link in ledger["links"]}
    questions = {q["id"]: q for q in ledger["questions"]}
    eligible = {}
    for q in load(fixture / "evaluation/gold.json"):
        allowed = set()
        for rid in questions[q["id"]]["links"]:
            link = routes[rid]
            if link["status"] == "resolved":
                allowed.update(line_pairs(link["target"]))
        claims = {}
        for c in q["claims"]:
            options = []
            for alt in c["alternatives"]:
                required = set()
                for span in alt:
                    lines = sources[span["document"]]
                    lo, hi = span["start_line"], span["end_line"]
                    assert 1 <= lo <= hi <= len(lines) and span["quote"] in "\n".join(lines[lo - 1 : hi])
                    required.update(line_pairs(span))
                assert required
                if required <= allowed:
                    options.append(required)
            if options:
                claims[c["id"]] = options
        eligible[q["id"]] = claims
    return sources, eligible


class CitationParser:
    def __init__(self, sources):
        self.sources = sources
        self.aliases = defaultdict(set)
        for filename, lines in sources.items():
            self.aliases[filename.casefold()].add(filename)
            title = next(line[2:].strip() for line in lines if line.startswith("# "))
            self.aliases[title.casefold()].add(filename)
        names = sorted(self.aliases, key=len, reverse=True)
        patterns = [r"[ \t]+".join(map(re.escape, n.split())) for n in names]
        self.names = re.compile(r"(?<![\w.-])(?:" + "|".join(patterns) + r")(?![\w-]|\.[\w])", re.I)
        self.files = {f.casefold() for f in sources}

    def parse(self, text):
        text = text.replace("*", "").replace("`", "").replace("__", "")
        text = re.sub(r"(?<!\w)_([^\n]+?)_(?!\w)", r"\1", text)
        matches = list(self.names.finditer(text))
        mentioned, pointed, ambiguous, invalid = set(), set(), set(), []
        for i, match in enumerate(matches):
            name = " ".join(match.group().casefold().split())
            docs = self.aliases[name]
            if len(docs) != 1:
                ambiguous.add(name)
                continue
            filename = next(iter(docs))
            mentioned.add(filename)
            stop = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            suffix = text[match.end() : stop].split("\n")[0]
            locator = LOCATOR.match(suffix)
            ranges = []
            if locator:
                at = locator.end()
                while found := RANGE_RE.match(suffix, at):
                    ranges.append((int(found[1]), int(found[2] or found[1])))
                    separator = MORE.match(suffix, found.end())
                    if not separator:
                        break
                    at = separator.end()
            if before := BEFORE.search(text[max(0, match.start() - 90) : match.start()]):
                ranges.append((int(before[1]), int(before[2] or before[1])))
            for lo, hi in ranges:
                if 1 <= lo <= hi <= len(self.sources[filename]):
                    pointed.update((filename, n) for n in range(lo, hi + 1))
                else:
                    invalid.append([filename, lo, hi])
        unknown = {m.group() for m in FILENAME.finditer(text) if m.group().casefold() not in self.files}
        return (
            mentioned,
            pointed,
            {
                "ambiguousNames": sorted(ambiguous),
                "unknownFiles": sorted(unknown),
                "invalidRanges": invalid,
                "handles": sorted(set(KNOWN_HANDLE.findall(text))),
            },
        )


def classify(options, mentioned, pointed, diagnostics):
    target_docs = {doc for alt in options for doc, _ in alt}
    if any(alt <= pointed for alt in options):
        return "coversTarget"
    if target_docs & {doc for doc, _ in pointed}:
        return "targetLinesIncomplete"
    if target_docs & {doc for doc, _, _ in diagnostics["invalidRanges"]}:
        return "targetRangeInvalid"
    if target_docs & mentioned:
        return "targetNamedWithoutLocatedLines"
    if mentioned:
        return "onlyOtherDocumentNamed"
    if any(diagnostics.values()):
        return "unresolvedLocator"
    return "noRecognizedOriginalCitation"


def collect(data):
    stats = {}
    for label, subset in [
        ("allEligible", data),
        ("correctAndEvidenceComplete", [r for r in data if r["correctAndEvidenceComplete"]]),
    ]:
        arms = {}
        for arm in ARMS:
            rows = [r for r in subset if r["arm"] == arm]
            coverage = Counter(v for r in rows for v in r["targetClaims"].values())
            arms[arm] = {
                "runs": len(rows),
                "runsCitingAllTargetClaims": sum(r["allTargetClaimsCited"] for r in rows),
                "targetClaims": sum(coverage.values()),
                "claimDisposition": dict(coverage),
            }
        stats[label] = arms
    return stats


def audit(transfer):
    panel = paths(transfer)
    sources, eligible = read_key(panel["fixture"])
    parser = CitationParser(sources)
    trial, score, grade = [load(panel[name]) for name in ("trial", "score", "answers")]
    fingerprint = digest(canonical(trial))
    assert fingerprint == score["trialsSHA256"] == grade["trialSHA256"]
    rows = []
    for t, s, g in zip(trial["trials"], score["rows"], grade["rows"], strict=True):
        k = (t["id"], t["repeat"], t["arm"])
        assert all(k == (x["id"], x["repeat"], x["arm"]) for x in (s, g))
        claims = eligible[t["id"]]
        if not claims:
            continue
        named, coordinates, diagnostics = parser.parse(t["answer"])
        decisions = {cid: classify(choices, named, coordinates, diagnostics) for cid, choices in claims.items()}
        rows.append(
            {
                "id": k[0],
                "repeat": k[1],
                "arm": k[2],
                "correctAndEvidenceComplete": g["pass"] and s["complete"],
                "allTargetClaimsCited": all(x == "coversTarget" for x in decisions.values()),
                "targetClaims": decisions,
                "recognizedDocuments": sorted(named),
                "recognizedCoordinates": sorted(map(list, coordinates)),
                **diagnostics,
            }
        )
    return {
        "trialSHA256": fingerprint,
        "eligibleClaims": {k: sorted(v) for k, v in eligible.items() if v},
        "summary": collect(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    options = cli.parse_args()
    result = {"rule": RULE, "primary": audit(False), "transfer": audit(True)}
    result["combined"] = collect(result["primary"]["rows"] + result["transfer"]["rows"])
    if options.write:
        import json

        Path(OUTPUT).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    else:
        assert load(OUTPUT) == result
    print(result["combined"])
