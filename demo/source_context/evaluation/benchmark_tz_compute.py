"""Cross-check the projected IANA computation against independently compiled COMPLETE signed-off publisher archives."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import statistics
import struct
import subprocess
import tarfile
import tempfile
import time
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

from fli_demo.tz_compute import Compiled
from fli_demo.tz_source import Release, require, sha

MEMBERS = (
    "africa",
    "antarctica",
    "asia",
    "australasia",
    "europe",
    "northamerica",
    "southamerica",
    "etcetera",
    "factory",
    "backward",
)
UTC = dt.UTC
EPOCH = dt.datetime(1970, 1, 1, tzinfo=UTC)


def transitions(body):
    """Read the TZif v2+ signed 64-bit transition seconds independently of ZoneInfo."""
    require(body[:4] == b"TZif", "Expected a TZif binary")
    g, s, leaps, n, types, chars = struct.unpack(">6I", body[20:44])
    if body[4:5] == b"\x00":
        return list(struct.unpack(f">{n}i", body[44 : 44 + 4 * n]))
    offset = 44 + 5 * n + 6 * types + chars + 8 * leaps + s + g
    require(body[offset : offset + 4] == b"TZif", "Missing 64-bit TZif header")
    n = struct.unpack(">I", body[offset + 32 : offset + 36])[0]
    return list(struct.unpack(f">{n}q", body[offset + 44 : offset + 44 + 8 * n]))


def describe(d):
    return d.replace(tzinfo=None), d.utcoffset(), d.tzname(), d.fold


def possible(naive, zone):
    vals = set()
    for fold in (0, 1):
        utc = naive.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) == naive:
            vals.add(utc.isoformat())
    return vals


def run(study, archives, zic):
    meta = json.loads((study / "provenance/sources.json").read_bytes())
    zic = shutil.which(str(zic))
    require(zic, "Missing local zic")
    counts = Counter()
    times = []
    compile_times = {}
    identical = []
    override = []
    start = dt.datetime(1850, 1, 1, 12, tzinfo=UTC)
    end = dt.datetime(2101, 1, 1, 12, tzinfo=UTC)
    with tempfile.TemporaryDirectory() as tmp:
        for ver in ("2026e", "2026f"):
            root = Path(tmp) / ver
            root.mkdir()
            path = archives / f"tzdata{ver}.tar.gz"
            require(sha(path.read_bytes()) == meta["releaseArchives"][path.name]["sha256"], "Original archive differs")
            with tarfile.open(path) as f:
                for member in MEMBERS:
                    (root / member).write_bytes(f.extractfile(member).read())
            out = root / "full"
            out.mkdir()
            subprocess.run([zic, "-b", "fat", "-d", out, *MEMBERS], cwd=root, check=True, capture_output=True)
            t = time.perf_counter()
            compiled = Compiled(Release(study, ver), zic)
            compile_times[ver] = round(time.perf_counter() - t, 5)
            for zone in sorted(compiled.release.zones):
                data = (out / zone).read_bytes()
                if sha(data) == compiled.object_hash["native"][zone]:
                    identical.append([ver, zone])
                else:
                    override.append([ver, zone])
                with (out / zone).open("rb") as f:
                    oracle = ZoneInfo.from_file(f, key=zone)
                cur = start
                while cur < end:
                    expected = cur.astimezone(oracle)
                    actual, _, _ = compiled.active(zone, cur)
                    require(describe(actual) == describe(expected), f"Daily full-release mismatch: {ver} {zone} {cur}")
                    cur += dt.timedelta(days=1)
                    counts["dailyInstants"] += 1
                for sec in transitions(data):
                    try:
                        when = EPOCH + dt.timedelta(seconds=sec)
                    except (OverflowError, ValueError):
                        continue
                    if not 2 <= when.year <= 9998:
                        continue
                    for delta in (-1, 0, 1):
                        instant = when + dt.timedelta(seconds=delta)
                        require(
                            describe(instant.astimezone(oracle)) == describe(compiled.active(zone, instant)[0]),
                            f"Transition mismatch: {ver} {zone} {instant}",
                        )
                        counts["transitionBoundaryInstants"] += 1
                    before = (when - dt.timedelta(seconds=1)).astimezone(oracle).replace(tzinfo=None)
                    after = when.astimezone(oracle).replace(tzinfo=None)
                    midpoint = min(before, after) + abs(after - before) / 2
                    for wall in {before, after, midpoint.replace(microsecond=0)}:
                        expected = possible(wall, oracle)
                        r = compiled.convert(zone, "local_to_utc", [wall.isoformat()])["calculation"]["results"][0]
                        require({x["utc"] for x in r["utcCandidates"]} == expected, "Local fold/gap candidate mismatch")
                        counts[("gap", "unique", "fold")[len(expected)] + "WallClocks"] += 1
                for year in (1851, 1900, 1965, 1974, 2000, 2026, 2027, 2050, 2099, 2500, 9000):
                    for month in (1, 4, 7, 10):
                        utc = dt.datetime(year, month, 15, 12, tzinfo=UTC)
                        s = utc.replace(tzinfo=None).isoformat() + "Z"
                        tick = time.perf_counter_ns()
                        r = compiled.convert(zone, "utc_to_local", [s])
                        times.append((time.perf_counter_ns() - tick) / 1e6)
                        require(
                            r["calculation"]["results"][0]["local"] == utc.astimezone(oracle).isoformat(),
                            "Public conversion mismatch",
                        )
                        counts["publicUTCSamples"] += 1
            for alias in compiled.release.aliases:
                target, _ = compiled.release.resolve(alias)
                with (out / alias).open("rb") as f:
                    oracle = ZoneInfo.from_file(f, key=alias)
                for year in (1880, 1945, 1965, 2026, 2027, 2050):
                    for month in (1, 7):
                        utc = dt.datetime(year, month, 15, 12, tzinfo=UTC)
                        r = compiled.convert(alias, "utc_to_local", [utc.replace(tzinfo=None).isoformat() + "Z"])
                        require(
                            r["calculation"]["canonicalZone"] == target
                            and r["calculation"]["results"][0]["local"] == utc.astimezone(oracle).isoformat(),
                            "Alias resolution mismatch",
                        )
                        counts["aliasInstants"] += 1
    times.sort()
    return {
        "checks": dict(counts),
        "dailyWindow": "[1850-01-01, 2101-01-01) at 12:00 UTC",
        "identicalOriginalTZifBinaries": len(identical),
        "nonByteIdenticalBinaries": override,
        "canonicalReleaseZones": 26,
        "compileSixLocalBuildsSeconds": compile_times,
        "warmReceiptMs": {"p50": statistics.median(times), "p95": times[int(len(times) * 0.95)], "max": max(times)},
        "compiler": compiled.compiler_version,
        "compilerSHA256": compiled.compiler_sha,
        "hostZoneInfoAnswerSource": False,
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--zic", default="zic")
    a = p.parse_args()
    print(json.dumps(run(a.study, a.archive_dir, a.zic), indent=2))
