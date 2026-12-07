"""Measure exact rule/edition coordinates and identical wording in the WCA treatment packets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from fli_demo.governing_source_mcp import library
from fli_demo.section_mcp import encoded

BASE = Path(__file__).resolve().parent
ARMS = ("plain", "context", "governing_context")
CITE = re.compile(r"(?P<file>paper-\d+\.md):L(?P<start>\d+)(?:-L?(?P<end>\d+))?")


def load(path):
    return json.loads(path.read_bytes())


def digest(value):
    return hashlib.sha256(value).hexdigest()


def save(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n")


def rows_to_lines(items):
    return {(s["document"], n) for s in items for n in range(s["start_line"], s["end_line"] + 1)}


def citations(answer):
    return sorted({(m["file"], int(m["start"]), int(m["end"] or m["start"])) for m in CITE.finditer(answer)})


class Evidence:
    def __init__(self, study):
        self.corpus = study / "corpus"
        self.keys = {x["id"]: x for x in load(BASE / "gold-references.json")}
        self.sources = {e["name"]: e for e in load(BASE / "sources.json")}
        self.lines = {}
        for name, entry in self.sources.items():
            raw = (self.corpus / name).read_bytes()
            assert digest(raw) == entry["sha256"]
            self.lines[name] = raw.decode().splitlines()
        self.locations = defaultdict(list)
        for name, lines in self.lines.items():
            for n, line in enumerate(lines, 1):
                if line.strip():
                    self.locations[self.sources[name]["publication"], line].append((name, n))

    def alternatives(self, file, low, high):
        # Exact contiguous original lines, including punctuation and literal rule number.
        # Other editions of the same publication qualify only for this wording diagnostic.
        text = self.lines[file][low - 1 : high]
        return [
            (doc, n, n + len(text) - 1)
            for doc, n in self.locations[self.sources[file]["publication"], text[0]]
            if self.lines[doc][n - 1 : n + len(text) - 1] == text
        ]

    def conditions(self, key, seen):
        out = {}
        for c in key["claims"]:
            if c.get("abstention"):
                continue
            refs = c["evidence"]
            dates = [r for r in refs if r["start"] == r["end"] == 3]
            substantive = [r for r in refs if r not in dates]

            def received(doc, start, end):
                return all((doc, n) in seen for n in range(start, end + 1))

            out[c["id"]] = {
                "allListedRanges": all(received(r["file"], r["start"], r["end"]) for r in refs),
                "allListedRuleRangesInNamedEdition": all(
                    received(r["file"], r["start"], r["end"]) for r in substantive
                ),
                "allRuleRangesVerbatimInSomeEdition": all(
                    any(received(*a) for a in self.alternatives(r["file"], r["start"], r["end"])) for r in substantive
                ),
                "requiresExplicitEdition": bool(dates),
                "allRequiredEditionStamps": all(received(r["file"], 3, 3) for r in dates) if dates else None,
            }
        return out

    def opening(self, study, *, publisher=False):
        arms = (*ARMS, "publisher_context") if publisher else ARMS
        factory = library
        if publisher:
            from fli_demo.publisher_metadata_mcp import library as publisher_library

            factory = publisher_library
        libs = {a: factory(self.corpus, a) for a in arms}
        activation = {
            "recognizedEditionFamilies": len(libs["governing_context"].context.families),
            "governingRegisters": sum(len(r) for r in libs["governing_context"].context.registers.values()),
        }
        counts = {a: Counter() for a in arms}
        cases = []
        try:
            for id_, case in self.keys.items():
                base = libs["plain"].search(case["question"])["sources"]
                outputs = {}
                for arm in arms:
                    p, why = libs[arm].packet(case["question"])
                    sources = p["sources"]
                    assert sources[: len(base)] == base
                    for s in sources:
                        n = s["document"]
                        low = s["start_line"]
                        high = s["end_line"]
                        assert (s["source_sha256"], s["text"].splitlines()) == (
                            self.sources[n]["sha256"],
                            self.lines[n][low - 1 : high],
                        )
                    flags = self.conditions(case, rows_to_lines(sources))
                    counts[arm].update(key for value in flags.values() for key, flag in value.items() if flag)
                    counts[arm]["positiveClaims"] += len(flags)
                    counts[arm]["additionalRanges"] += len(sources) - len(base)
                    counts[arm]["editionStampsDelivered"] += len({doc for doc, n in rows_to_lines(sources) if n == 3})
                    counts[arm]["questionsWithAnyEditionStamp"] += any(n == 3 for _, n in rows_to_lines(sources))
                    outputs[arm] = {
                        "orderedPacketSHA256": digest(encoded(p).encode()),
                        "claims": flags,
                        "citations": [s["citation"] for s in sources],
                        "additionalRelations": dict(Counter(r["relation"] for x in why for r in x["selection"])),
                    }
                activation["questionsWithDifferentV2Packet"] = activation.get("questionsWithDifferentV2Packet", 0) + (
                    outputs["governing_context"]["orderedPacketSHA256"] != outputs["context"]["orderedPacketSHA256"]
                )
                cases.append({"id": id_, "category": case["category"], "opening": outputs})
        finally:
            for lib in libs.values():
                lib.db.close()
        if publisher:
            activation["documentsWithPublisherField"] = len(libs["publisher_context"].context.by_doc)
            activation["questionsWithDifferentPublisherPacket"] = sum(
                row["opening"]["publisher_context"]["orderedPacketSHA256"]
                != row["opening"]["context"]["orderedPacketSHA256"]
                for row in cases
            )
        return {
            "method": "Exact documented ranges; line 3 is the original explicit date in all six books. The "
            "identical-wording diagnostic accepts the same contiguous original rule lines elsewhere in another "
            "edition of the same Regulations/Guidelines publication. It cannot establish which edition applies. "
            "Annotated ranges may include alternative equivalent citations, so exact all-ranges coverage is "
            "descriptive. A hash/coordinate binding can be genuine even when the reader never saw the edition stamp.",
            "manifestSHA256": digest((study / "evaluation/manifest.json").read_bytes()),
            "uniqueQuestions": len(cases),
            "governingActivation": activation,
            "openingTotals": counts,
            "cases": cases,
            "azureRequests": 0,
            "modelCalls": 0,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--publisher-development", action="store_true")
    args = parser.parse_args()
    save(args.output, Evidence(args.study).opening(args.study, publisher=args.publisher_development))
