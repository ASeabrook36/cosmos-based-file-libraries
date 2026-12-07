"""Parse the certified, human-readable IANA Zone/Rule/Link projections and bind their original source coordinates."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z][A-Za-z0-9_+-]*)*")
RULE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}")
YEAR = re.compile(r"\d{1,4}")
TIME = re.compile(r"[+-]?\d{1,3}(?::[0-5]\d(?::[0-5]\d)?)?")
MONTH = re.compile(r"Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec")
WEEKDAY = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
DAY = re.compile(rf"(?:[1-9]|[12]\d|3[01]|last{WEEKDAY}|{WEEKDAY}(?:>=|<=)(?:[1-9]|[12]\d|3[01]))")
FORMAT = re.compile(r"(?:[a-zA-Z0-9+-]|%[sz])+(?:/(?:[a-zA-Z0-9+-]|%[sz])+)?")
AT = re.compile(TIME.pattern + r"[wsugz]?")


def sha(body):
    return hashlib.sha256(body).hexdigest()


def require(test, message):
    if not test:
        raise ValueError(message)


def safe_zone(name):
    require(isinstance(name, str) and len(name) <= 128 and ZONE.fullmatch(name), "Invalid zone or alias identifier")
    return name


def validate(kind, cells):
    """Accept a bounded inert subset of IANA source fields; zic performs the detailed temporal validation."""
    if kind == "Rule":
        require(len(cells) == 9, "Expected nine Rule fields")
        name, start, end, typ, month, day, at, save, letters = cells
        require(
            RULE.fullmatch(name)
            and YEAR.fullmatch(start)
            and (YEAR.fullmatch(end) or end in {"only", "max"})
            and typ == "-"
            and MONTH.fullmatch(month)
            and DAY.fullmatch(day)
            and AT.fullmatch(at)
            and TIME.fullmatch(save)
            and re.fullmatch(r"[A-Za-z]{1,6}|-", letters),
            "Unsupported Rule fields",
        )
    elif kind == "Zone":
        require(len(cells) == 5, "Expected five Zone fields")
        name, offset, rules, fmt, until = cells
        if name:
            safe_zone(name)
        require(
            TIME.fullmatch(offset)
            and (rules == "-" or TIME.fullmatch(rules) or RULE.fullmatch(rules))
            and FORMAT.fullmatch(fmt),
            "Unsupported Zone fields",
        )
        fields = until.split()
        require(
            len(fields) <= 4
            and all(pattern.fullmatch(value) for pattern, value in zip((YEAR, MONTH, DAY, AT), fields, strict=False)),
            "Unsupported Zone UNTIL",
        )
    elif kind == "Link":
        require(len(cells) == 2, "Expected two Link fields")
        for value in cells:
            safe_zone(value)
    else:
        raise ValueError("Unsupported tzdata directive")


@dataclass(frozen=True)
class Record:
    kind: str
    key: str
    cells: tuple[str, ...]
    file: str
    line: int
    header: int
    original: int


def ranges(numbers):
    out = []
    for n in sorted(set(numbers)):
        if out and out[-1][1] + 1 == n:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


class Release:
    """All output tokens originate in the hash-bound projected corpus. The line map supplies provenance only."""

    def __init__(self, study: Path, version: str):
        receipt = study / "provenance/compute-sources.json"
        certified = json.loads(receipt.read_bytes())
        require(
            isinstance(version, str) and re.fullmatch(r"\d{4}[a-z]+", version) and version in certified["releases"],
            "Release is unavailable in this library",
        )
        self.version = version
        self.certificate_sha = sha(receipt.read_bytes())
        spec = certified["releases"][version]
        self.upstream_sha = spec["archiveSHA256"]
        map_body = (study / "provenance/line-map.json").read_bytes()
        require(sha(map_body) == certified["lineMapSHA256"], "Provenance line map differs from the closure certificate")
        maps = json.loads(map_body)
        self.lines = {}
        self.files = {}
        self.members = {}
        self.groups = defaultdict(list)
        self.records = []
        for file, expected in sorted(spec["files"].items()):
            require(Path(file).name == file and file.endswith(".md"), "Invalid source filename")
            raw = (study / "corpus" / file).read_bytes()
            require(sha(raw) == expected["sha256"], "Projected source hash mismatch: " + file)
            lines = raw.decode().splitlines()
            descriptor = maps[file]
            member = descriptor["member"]
            coords = descriptor["lines"]
            require(
                descriptor["release"] == version and member == expected["member"] and len(coords) == len(lines),
                "Source map scope mismatch",
            )
            self.files[file] = sha(raw)
            self.members[file] = member
            self.lines[file] = lines
            header = None
            for n, (text, coord) in enumerate(zip(lines, coords, strict=True), 1):
                if coord["type"] == "column-header":
                    header = n
                elif coord["type"] == "record":
                    require(header is not None and text.startswith("| ") and text.endswith(" |"), "Malformed record")
                    # The supported IANA field grammar contains no Markdown escapes.
                    cells = tuple(v.strip() for v in text[2:-2].split(" | "))
                    kind, key = coord["kind"], coord["key"]
                    validate(kind, cells)
                    if kind == "Zone":
                        require(not cells[0] or key == cells[0], "Zone header does not match record")
                    else:
                        require(key == cells[0 if kind == "Rule" else 1], "Source key mismatch")
                    rec = Record(kind, key, cells, file, n, header, coord["start"])
                    self.groups[kind, key].append(rec)
                    self.records.append(rec)
                elif coord["type"] == "layout":
                    require(not text or re.fullmatch(r"\| (?:--- \| )*--- \|", text), "Unexpected directive in layout")
                elif coord["type"] == "release-and-member":
                    require(text == f"# IANA Time Zone Database {version} — {member}", "Unexpected release title")
                elif coord["type"] == "native-group":
                    require(
                        re.fullmatch(r"## (?:Zone|Rule) [A-Za-z0-9_+/\-]+", text), "Unexpected native group heading"
                    )
                elif coord["type"] == "source-heading":
                    require(member == "backward" and text.startswith("## "), "Unexpected source heading")
                else:
                    raise ValueError("Unrecognized projected source row type")
        require(
            {kind + " " + key: len(v) for (kind, key), v in self.groups.items()} == spec["groups"],
            "Missing or extra group in the certified computational source",
        )
        self.zones = {k for kind, k in self.groups if kind == "Zone"}
        self.aliases = {k: v[0] for (kind, k), v in self.groups.items() if kind == "Link"}
        require(not self.zones & self.aliases.keys(), "A name is both a Zone and a Link")
        for key in self.zones:
            group = self.groups["Zone", key]
            require(
                group[0].cells[0] == key
                and all(not p.cells[0] for p in group[1:])
                and all(p.cells[-1] for p in group[:-1])
                and not group[-1].cells[-1],
                "Incomplete or non-contiguous Zone era history: " + key,
            )
            for row in group:
                rule = row.cells[2]
                require(
                    rule == "-" or TIME.fullmatch(rule) or ("Rule", rule) in self.groups, "Missing named rules: " + rule
                )
        for key in self.aliases:
            self.resolve(key)

    def resolve(self, name):
        safe_zone(name)
        chain = []
        seen = set()
        while name in self.aliases:
            require(name not in seen, "Cyclic alias chain")
            seen.add(name)
            edge = self.aliases[name]
            chain.append(edge)
            name = edge.cells[0]
        require(name in self.zones, "Zone or alias is absent from this projected release")
        return name, chain

    def closure(self, name):
        canonical, edges = self.resolve(name)
        eras = self.groups["Zone", canonical]
        dependencies = list(edges) + list(eras)
        for rule in dict.fromkeys(r.cells[2] for r in eras):
            dependencies.extend(self.groups.get(("Rule", rule), ()))
        return dependencies

    def evidence(self, records):
        refs = defaultdict(set)
        for r in records:
            refs[r.file].update((1, r.header, r.line))
        return [
            {
                "document": f,
                "start_line": a,
                "end_line": b,
                "source_sha256": self.files[f],
                "text": "\n".join(self.lines[f][a - 1 : b]),
                "citation": f"{f}:L{a}-L{b}",
            }
            for f, ns in sorted(refs.items())
            for a, b in ranges(ns)
        ]

    def dependency_receipt(self, name):
        grouped = defaultdict(list)
        for r in self.closure(name):
            grouped[r.file].append(r)
        return [
            {
                "document": f,
                "source_sha256": self.files[f],
                "member": self.members[f],
                "snapshotLineRanges": ranges(r.line for r in records),
                "upstreamLineRanges": ranges(r.original for r in records),
            }
            for f, records in sorted(grouped.items())
        ]
