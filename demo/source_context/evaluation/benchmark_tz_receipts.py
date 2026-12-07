"""Check conversion receipts against publisher records, full compiled transitions and tag attribution."""

import argparse
import datetime as dt
import json
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

from benchmark_tz_compute import EPOCH, MEMBERS, UTC, possible, transitions

from fli_demo.section_mcp import encoded
from fli_demo.tz_mcp import DEFAULT, TimeServer
from fli_demo.tz_receipts import bind_results, resolve_answer
from fli_demo.tz_source import require, sha

sys.path.insert(0, str(DEFAULT / "provenance"))
from verify_compute_closure import parse_member  # noqa: E402


def summarize(values):
    return {"p50": round(statistics.median(values), 6), "p95": round(sorted(values)[int(0.95 * (len(values) - 1))], 6)}


def cases(binary, oracle, canonical):
    stamps = [f"{yr}-{mo:02}-15T12:15:00Z" for yr in (1900, 1965, 2026, 2099) for mo in (1, 7)]
    yield "utc_to_local", stamps, 0
    yield "local_to_utc", [x[:-1] for x in stamps], 0
    if not canonical:
        return
    for sec in transitions(binary.read_bytes()):
        try:
            when = EPOCH + dt.timedelta(seconds=sec)
        except OverflowError:
            continue
        if not 1850 <= when.year <= 2100:
            continue
        before = when - dt.timedelta(seconds=1)
        wall_before = before.astimezone(oracle).replace(tzinfo=None)
        wall_after = when.astimezone(oracle).replace(tzinfo=None)
        middle = (min(wall_before, wall_after) + abs(wall_after - wall_before) / 2).replace(microsecond=0)
        yield "utc_to_local", [x.replace(tzinfo=None).isoformat() + "Z" for x in (before, when)], 1
        yield "local_to_utc", [x.isoformat() for x in sorted({wall_before, middle, wall_after})], 0


def run(study, archives, zic):
    counters = Counter()
    ordinary = []
    binding = []
    coords = set()
    all_handles = {}
    expected_hashes = json.loads((study / "provenance/sources.json").read_bytes())["releaseArchives"]
    server = TimeServer(study, True, zic)
    with tempfile.TemporaryDirectory() as temp:
        for edition in ("2026e", "2026f"):
            path = archives / ("tzdata" + edition + ".tar.gz")
            require(sha(path.read_bytes()) == expected_hashes[path.name]["sha256"], "Original archive hash differs")
            prefix = Path(temp) / edition
            prefix.mkdir()
            originals = {}
            with tarfile.open(path) as f:
                for member in MEMBERS:
                    body = f.extractfile(member).read()
                    (prefix / member).write_bytes(body)
                    for (kind, key), line, cells in parse_member(body.decode()):
                        originals[member, line] = kind, key, tuple(cells)
            out = prefix / "oracle"
            out.mkdir()
            subprocess.run([zic, "-b", "fat", "-d", str(out), *MEMBERS], check=True, cwd=prefix, capture_output=True)
            server.call(
                "convert_time",
                {
                    "release": edition,
                    "zone": "America/Havana",
                    "direction": "utc_to_local",
                    "timestamps": ["2026-01-15T12:00Z"],
                },
            )
            compiled = server.releases[edition]
            release = compiled.release
            row_index = {(r.file, r.line): r for r in release.records}
            names = sorted(release.zones | release.aliases.keys())
            for zone in names:
                canonical, links = release.resolve(zone)
                with (out / canonical).open("rb") as f:
                    oracle = ZoneInfo.from_file(f, key=canonical)

                counters["zoneAliasesAndEditions"] += 1
                for direction, stamps, tick in cases(out / zone, oracle, zone == canonical):
                    counters["fullArchiveTransitionInstants"] += tick
                    a = {"release": edition, "zone": zone, "direction": direction, "timestamps": stamps}
                    t = time.perf_counter_ns()
                    p = server.call("convert_time", a)
                    ordinary.append((time.perf_counter_ns() - t) / 1e6)
                    t = time.perf_counter_ns()
                    q = bind_results(p, compiled)
                    binding.append((time.perf_counter_ns() - t) / 1e6)
                    counters["packets"] += 1
                    for result in q["calculation"]["results"]:
                        h = result["citeResult"][1:-1]
                        raw = dt.datetime.fromisoformat(result["input"].removesuffix("Z"))
                        if direction == "utc_to_local":
                            instants = [raw.replace(tzinfo=UTC)]
                            require(result["local"] == instants[0].astimezone(oracle).isoformat(), "Wrong local output")
                        else:
                            instants = [raw.replace(tzinfo=oracle, fold=f).astimezone(UTC) for f in (0, 1)]
                            require(
                                {c["utc"] for c in result["utcCandidates"]} == possible(raw, oracle), "Bad candidates"
                            )
                            counters[result["status"] + "Results"] += 1
                        used = set(links)
                        for utc in set(instants):
                            _, records, _ = compiled.active(canonical, utc)
                            used.update(records)
                        actual = set()
                        for s in q["resultSources"][h]:
                            doc, lo, hi = re.fullmatch(r"(.+):L(\d+)-L(\d+)", s["citation"]).groups()
                            row = row_index[doc, int(lo)]
                            require(
                                lo == hi and (s["kind"], s["sourceSHA256"]) == (row.kind, release.files[row.file]),
                                "Native source receipt row mismatch",
                            )
                            require(
                                (row.kind, row.key, row.cells) == originals[s["member"], s["upstreamLine"]],
                                "Receipt does not match the original archive line",
                            )
                            actual.add(row)
                            coords.add((edition, s["member"], s["upstreamLine"]))
                        require(actual == used, "Receipt includes missing/extraneous/non-contributing data rows")
                        signature = encoded([edition, zone, direction, result, q["resultSources"][h]])
                        require(
                            h not in all_handles or all_handles[h] == signature, "Receipt collision across all requests"
                        )
                        all_handles[h] = signature
                        displayed, seen, issue = resolve_answer("value " + result["citeResult"], [q])
                        require(
                            not issue and seen == [h] and displayed.count("[") == len(actual),
                            "Rendered wrong range set",
                        )
                        counters["individualResults"] += 1
                        counters["sourceBindings"] += len(actual)

    return {
        "checks": dict(counters),
        "distinctResultHandles": len(all_handles),
        "distinctPublisherLineCoordinates": len(coords),
        "warmOrdinaryPacketMs": summarize(ordinary),
        "warmAddedReceiptBindingMs": summarize(binding),
        "timingUnit": "per batched request, excluding client serialization and compiler startup",
        "compilerSHA256": sha(Path(zic).read_bytes()),
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, default=DEFAULT)
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--zic", default="zic")
    a = p.parse_args()
    zic = shutil.which(a.zic)
    if not zic:
        p.error("Local zic is required")
    print(json.dumps(run(a.study, a.archive_dir, zic), indent=2))
