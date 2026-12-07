"""Build bounded generation-scoped identifier postings from the native importer's exact source maps."""

from __future__ import annotations

import gzip
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .context_projection import identifier
from .context_projection_records import packed, sha
from .table_lookup import KEY_FIELD, normal
from .table_search import IDENTIFIER, fiscal_years

FORMAT = "native-exact-v2"
MAX_RECORD = 64 * 1024
SOURCE_TARGET = 24 * 1024
PAGE_ROWS = 32
INLINE = 12
POSTING_PAGE = 128


def cells(text: str) -> list[str]:
    line = text.rstrip("\r\n")
    if "\\" in line:
        from .native_source_audit import split_cells

        return split_cells(line)
    if not (line.startswith("| ") and line.endswith(" |")):
        raise ValueError("Malformed native table row")
    return line[2:-2].split(" | ")


def key_id(field, value, sheet):
    return "k:" + sha(packed([field, value, sheet]).encode())


def post_id(key, year, page):
    return f"{key}:{year}:{page}"


def page_id(sheet, number):
    return f"s:{sheet}:{number}"


def bounded(data):
    raw = packed(data).encode()
    if len(raw) > MAX_RECORD:
        raise ValueError("Native exact record exceeds the 64 KiB limit")
    return raw


@dataclass
class NativePlan:
    source: str
    identity: str
    original_sha: str
    sheets: list
    routing: dict
    records: dict
    sample: bool

    @classmethod
    def build(cls, library: Path, original: str, originals=None, *, allow_samples=False):
        identifier(original)
        meta = json.loads((library / "provenance/manifest.json").read_bytes())
        if meta["schema"] != "fli.native-library.v1":
            raise ValueError("Unrecognized native library manifest")
        original_sha = meta["originals"][original]["sha256"]
        if originals is not None and sha((originals / original).read_bytes()) != original_sha:
            raise ValueError("Native original differs from its sealed manifest")
        tables = []
        identities = {}
        posting = defaultdict(list)
        scopes = defaultdict(set)
        records = {}
        sampled = False
        for name, bound in sorted(meta["snapshots"].items()):
            if bound["source"] != original:
                continue
            identifier(name)
            body = (library / "corpus" / name).read_bytes()
            map_bytes = (library / "provenance" / (name + ".json.gz")).read_bytes()
            if sha(body) != bound["sha256"] or sha(map_bytes) != bound["mapSHA256"]:
                raise ValueError("Native snapshot or coordinate map differs from its sealed manifest")
            loc = json.loads(gzip.decompress(map_bytes))
            if (loc["file"], loc["snapshot"], loc["sourceSHA256"], loc["snapshotSHA256"], loc["kind"]) != (
                original,
                name,
                original_sha,
                bound["sha256"],
                bound["kind"],
            ):
                raise ValueError("Native original/map identity mismatch")
            identities[name] = [bound["sha256"], bound["mapSHA256"]]
            if loc["kind"] != "worksheet":
                continue
            sample = loc["selection"] != "complete" or loc["availableRows"] != loc["selectedRows"]
            if sample and not allow_samples:
                raise ValueError("A sampled native table requires explicit opt-in")
            sampled |= sample
            lines = body.decode().splitlines(keepends=True)
            if len(lines) != loc["lineCount"]:
                raise ValueError("Native line count mismatch")
            hdr = [r for r in loc["ranges"] if r[5] == "header"]
            if len(hdr) != 1 or hdr[0][0] != hdr[0][1]:
                raise ValueError("Expected one physical worksheet header")
            head = hdr[0]
            labels = cells(lines[head[0] - 1])
            left = head[3]
            if len(labels) != head[4] - left + 1:
                raise ValueError("Native header width mismatch")
            cols = {i: normal(n) for i, n in enumerate(labels) if IDENTIFIER.search(n) or KEY_FIELD.search(n)}
            if not cols:
                continue
            idx = len(tables)
            pre = []
            for lo, hi, xl, first, last, role, _ in loc["ranges"]:
                if role in {"title", "context", "header"}:
                    pre.extend([n, xl + n - lo, first, last, role, lines[n - 1]] for n in range(lo, hi + 1))
            table = {
                "snapshot": name,
                "snapshotSHA256": bound["sha256"],
                "mapSHA256": bound["mapSHA256"],
                "sheet": loc["sheet"],
                "headerLine": head[0],
                "firstColumn": left,
                "labels": labels,
                "preamble": pre,
                "partialFields": sorted(set(cols.values())) if sample else [],
            }
            tables.append(table)
            sheet_scopes = {f: set() for f in cols.values()}
            for f in sheet_scopes:
                scopes.setdefault(f, set())
            fiscal_cols = [i for i, h in enumerate(labels) if re.sub(r"\W", "", normal(h)) in ("fy", "fiscalyear")]
            common_years = fiscal_years(" ".join([*(v[5] for v in pre if v[4] == "title"), *labels]))
            rows = []
            size = page = seen = 0
            previous = 0
            for lo, hi, xl, first, last, role, _ in loc["ranges"]:
                if role != "data":
                    continue
                if not (previous < lo <= hi <= len(lines) and first == left and last - first + 1 == len(labels)):
                    raise ValueError("Invalid native table row span or width")
                previous = hi
                for n in range(lo, hi + 1):
                    raw = lines[n - 1]
                    row = cells(raw)
                    if len(row) != len(labels):
                        raise ValueError("Native data width differs from printed columns")
                    row_size = len(raw.encode())
                    if rows and (len(rows) >= PAGE_ROWS or size + row_size > SOURCE_TARGET):
                        records[page_id(idx, page)] = rows
                        rows = []
                        size = 0
                        page += 1
                    rows.append([n, xl + n - lo, raw])
                    size += row_size
                    years = common_years | {
                        int(row[i]) for i in fiscal_cols if re.fullmatch(r"(?:19|20|21)\d\d", row[i])
                    }
                    year = next(iter(years)) if len(years) == 1 else 0
                    for column, field in cols.items():
                        value = normal(row[column])
                        if value and len(value) <= 100:
                            posting[idx, field, value].append([idx, n, page, year])
                            scopes[field].add(year)
                            sheet_scopes[field].add(year)
                    seen += 1
            if rows:
                records[page_id(idx, page)] = rows
            table["routing"] = {k: sorted(v) for k, v in sheet_scopes.items()}
            if seen != loc["selectedRows"]:
                raise ValueError("Native row count differs from its projection")
        if not identities:
            raise ValueError("No snapshot for the requested original")
        for (idx, field, value), hits in posting.items():
            key = key_id(field, value, idx)
            years = defaultdict(list)
            for h in hits:
                years[h[3]].append(h)
            head = {
                "field": field,
                "value": value,
                "total": len(hits),
                "scopes": {str(y): len(v) for y, v in years.items()},
            }
            if len(hits) <= INLINE:
                head["rows"] = hits
            else:
                groups = {"all": hits}
                if len(years) > 1:
                    groups.update(years)
                for scope, rows in groups.items():
                    for start in range(0, len(rows), POSTING_PAGE):
                        records[post_id(key, scope, start // POSTING_PAGE)] = rows[start : start + POSTING_PAGE]
            records[key] = head
        return cls(
            original,
            sha(packed([FORMAT, original_sha, identities]).encode()),
            original_sha,
            tables,
            {f: sorted(ys) for f, ys in scopes.items()},
            records,
            sampled,
        )
