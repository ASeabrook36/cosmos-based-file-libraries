"""Compile only the projected IANA records and compute UTC or local times with original-line provenance."""

from __future__ import annotations

import datetime as dt
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

from fli_demo.tz_source import require, sha


def seconds(value):
    sign = -1 if value.startswith("-") else 1
    parts = [int(v) for v in value.lstrip("+-").split(":")]
    return sign * sum(n * unit for n, unit in zip(parts, (3600, 60, 1), strict=False))


ERA_PROBES = ("era0", "era1")
RULE_PROBES = ("rule0", "rule1", "rule2")
PROBES = (*ERA_PROBES, *RULE_PROBES)


def tag(index, width):
    require(0 <= index < 8**width, "Projected release exceeds attribution tag capacity")
    return "".join(chr(ord("A") + int(d)) for d in format(index, f"0{width}o"))


def emitted(rec, variant, index):
    c = list(rec.cells)
    if rec.kind == "Zone":
        if variant in ERA_PROBES:
            c[3] = "EE" + tag(index, 2)[int(variant[-1])]
        elif variant in RULE_PROBES:
            # Only alphabetic abbreviation letters are substituted. UTC offsets,
            # rule dates/times, SAVE amounts, UNTIL boundaries and names are unchanged.
            c[3] = "RR%s" if re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", c[2]) else "FIX"
        first = "Zone\t" + c[0] if c[0] else ""
        return first + "\t" + "\t".join(c[1:4]) + ("\t" + c[4] if c[4] else "")
    if rec.kind == "Rule" and variant in RULE_PROBES:
        c[-1] = tag(index, 3)[int(variant[-1])]
    return rec.kind + "\t" + "\t".join(c)


class Compiled:
    def __init__(self, release, zic):
        self.release = release
        available = shutil.which(zic)
        require(available, "A local zic executable is required")
        self.compiler = Path(available).resolve()
        self.compiler_version = subprocess.run(
            [self.compiler, "--version"], capture_output=True, text=True, timeout=5, check=True
        ).stdout.strip()
        self.compiler_sha = sha(self.compiler.read_bytes())
        self.tables = {}
        # Eight distinct labels per probe fit older zic abbreviation-table limits.
        self.by_kind = {k: [r for r in release.records if r.kind == k] for k in ("Zone", "Rule", "Link")}
        self.ordinal = {r: i for g in self.by_kind.values() for i, r in enumerate(g)}
        self.eras = {}
        for name in release.zones:
            for i, r in enumerate(release.groups["Zone", name]):
                self.ordinal[r] = i
                self.eras[name, tag(i, 2)] = r
        self.rules = {tag(i, 3): r for i, r in enumerate(self.by_kind["Rule"])}
        self.build_hash = {}
        self.object_hash = {}
        with tempfile.TemporaryDirectory(prefix="fli-projected-iana-") as path:
            root = Path(path)
            for variant in ("native", *PROBES):
                source = "\n".join(emitted(r, variant, self.ordinal[r]) for r in release.records) + "\n"
                self.build_hash[variant] = sha(source.encode())
                file = root / (variant + ".tz")
                file.write_text(source)
                directory = root / variant
                directory.mkdir()
                result = subprocess.run(
                    [self.compiler, "-b", "fat", "-d", directory, file],
                    cwd=root,
                    timeout=20,
                    text=True,
                    capture_output=True,
                    env={"LC_ALL": "C", "TZ": "UTC"},
                )
                require(result.returncode == 0, "zic rejected projected data: " + result.stderr[-1500:])
                self.tables[variant] = {}
                self.object_hash[variant] = {}
                for zone in sorted(release.zones):
                    data = (directory / zone).read_bytes()
                    self.object_hash[variant][zone] = sha(data)
                    self.tables[variant][zone] = ZoneInfo.from_file(io.BytesIO(data), key=zone)

    def active(self, canonical, utc):
        native = utc.astimezone(self.tables["native"][canonical])
        tags = [utc.astimezone(self.tables[v][canonical]) for v in PROBES]
        require(
            all(t.utcoffset() == native.utcoffset() for t in tags), "Attribution probe changed the requested offset"
        )
        era_tags = [t.tzname() or "" for t in tags[: len(ERA_PROBES)]]
        require(all(re.fullmatch("EE[A-H]", v) for v in era_tags), "The active Zone era could not be attributed")
        era = self.eras.get((canonical, "".join(v[-1] for v in era_tags)))
        require(era is not None, "Attributed era belongs to another zone")
        tagged = [t.tzname() or "" for t in tags[len(ERA_PROBES) :]]
        rule = None
        if all(re.fullmatch("RR[A-H]", s) for s in tagged):
            rule = self.rules.get("".join(s[-1] for s in tagged))
            require(rule is not None and rule.key == era.cells[2], "Active rule attribution does not match the era")
        fixed = era.cells[2]
        saving = seconds(rule.cells[7]) if rule else seconds(fixed) if re.fullmatch(r"[+-]?\d+(?::\d+)*", fixed) else 0
        require(
            seconds(era.cells[1]) + saving == int(native.utcoffset().total_seconds()),
            "The attributed source fields do not explain the compiled offset",
        )
        eras = self.release.groups["Zone", canonical]
        position = eras.index(era)
        sources = [era] + ([eras[position - 1]] if position else []) + ([rule] if rule else [])
        return (
            native,
            sources,
            {
                "era": f"{era.file}:L{era.line}-L{era.line}",
                "ruleLetterSource": f"{rule.file}:L{rule.line}-L{rule.line}" if rule else None,
            },
        )

    def convert(self, zone, direction, timestamps):
        canonical, links = self.release.resolve(zone)
        require(direction in {"utc_to_local", "local_to_utc"}, "Unknown conversion direction")
        require(isinstance(timestamps, list) and 1 <= len(timestamps) <= 12, "Supply one to twelve ISO timestamps")
        native = self.tables["native"][canonical]
        rows = list(links)
        items = []
        for stamp in timestamps:
            require(
                isinstance(stamp, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z?", stamp),
                "Supply a whole-minute or whole-second ISO timestamp; UTC inputs may end with Z",
            )
            if direction == "local_to_utc":
                require(not stamp.endswith("Z"), "Local clock input cannot have a UTC designator")
            clock = dt.datetime.fromisoformat(stamp.removesuffix("Z"))
            require(2 <= clock.year <= 9998, "Timestamp is outside the supported calendar range")
            if direction == "utc_to_local":
                utc = clock.replace(tzinfo=dt.UTC)
                local, refs, attribution = self.active(canonical, utc)
                rows.extend(refs)
                items.append(
                    {
                        "input": stamp,
                        "utc": utc.isoformat(),
                        "local": local.isoformat(),
                        "utcOffsetSeconds": int(local.utcoffset().total_seconds()),
                        "abbreviation": local.tzname(),
                        "fold": local.fold,
                        "sourceRows": attribution,
                    }
                )
                continue
            candidates = {}
            probes = []
            for fold in (0, 1):
                utc = clock.replace(tzinfo=native, fold=fold).astimezone(dt.UTC)
                local, refs, attribution = self.active(canonical, utc)
                rows.extend(refs)
                probes.append(attribution)
                if local.replace(tzinfo=None) == clock:
                    candidates[utc] = {
                        "utc": utc.isoformat(),
                        "local": local.isoformat(),
                        "fold": local.fold,
                        "abbreviation": local.tzname(),
                        "utcOffsetSeconds": int(local.utcoffset().total_seconds()),
                        "sourceRows": attribution,
                    }
            found = [candidates[t] for t in sorted(candidates)]
            result = {"input": stamp, "status": ("gap", "unique", "fold")[len(found)], "utcCandidates": found}
            if not found:
                result["roundTripProbeSources"] = probes
            items.append(result)
        material = {
            "release": self.release.version,
            "zone": zone,
            "canonicalZone": canonical,
            "direction": direction,
            "results": items,
        }
        receipt = {
            "compiler": self.compiler_version,
            "compilerSHA256": self.compiler_sha,
            "sourceCertificateSHA256": self.release.certificate_sha,
            "publisherArchiveSHA256": self.release.upstream_sha,
            "compilerInputSHA256": self.build_hash["native"],
            "zoneObjectSHA256": self.object_hash["native"][canonical],
            "attributionInputSHA256": {k: v for k, v in self.build_hash.items() if k != "native"},
            "dependencies": self.release.dependency_receipt(zone),
        }
        receipt["computationSHA256"] = sha(
            json.dumps([material, receipt], sort_keys=True, separators=(",", ":")).encode()
        )
        return {
            "kind": "computed_time",
            "calculation": material,
            "receipt": receipt,
            "sources": self.release.evidence(rows),
        }
