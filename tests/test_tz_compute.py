import json
import shutil

import pytest

from fli_demo.tz_compute import Compiled
from fli_demo.tz_mcp import DEFAULT, TimeServer
from fli_demo.tz_source import Release, safe_zone, sha, validate


@pytest.fixture(scope="module")
def zones():
    if not shutil.which("zic"):
        pytest.skip("The optional IANA computation adapter requires a local zic executable")
    return {v: Compiled(Release(DEFAULT, v), "zic") for v in ("2026e", "2026f")}


def test_release_pinned_conversion_offsets_aliases_and_source_refs(zones):
    observed = []
    for v in zones:
        d = zones[v].convert("Cuba", "utc_to_local", ["2026-11-01T07:00Z"])
        assert d["calculation"]["canonicalZone"] == "America/Havana"
        computed = d["calculation"]["results"][0]
        observed.append(computed["utcOffsetSeconds"])
        assert any(row["document"] == "backward-" + v + ".md" for row in d["sources"])
        assert computed["sourceRows"]["era"].startswith("northamerica-" + v + ".md:")
        assert len(d["receipt"]["computationSHA256"]) == 64
        for row in d["sources"]:
            file = DEFAULT / "corpus" / row["document"]
            assert sha(file.read_bytes()) == row["source_sha256"]
            assert "\n".join(file.read_text().splitlines()[row["start_line"] - 1 : row["end_line"]]) == row["text"]
    assert observed == [-18000, -14400]


def test_gap_fold_and_ordinary_local_time(zones):
    rows = zones["2026f"].convert(
        "Australia/Sydney", "local_to_utc", ["2026-04-05T02:15", "2026-10-04T02:15", "2026-06-15T02:15"]
    )["calculation"]["results"]
    assert [r["status"] for r in rows] == ["fold", "gap", "unique"]
    assert [c["utc"] for c in rows[0]["utcCandidates"]] == ["2026-04-04T15:15:00+00:00", "2026-04-04T16:15:00+00:00"]
    assert rows[1]["utcCandidates"] == [] and len(rows[1]["roundTripProbeSources"]) == 2
    assert rows[2]["utcCandidates"][0]["fold"] == 0


@pytest.mark.parametrize(
    "name", ["../zone", "/America/Havana", "America//Havana", "../x/../y", "A\\B", "A.B", "A/\nB", ""]
)
def test_names_are_safe_inert_components(name):
    with pytest.raises(ValueError):
        safe_zone(name)


@pytest.mark.parametrize(
    ("kind", "cells"),
    [
        ("Leap", ["2026", "Dec"]),
        ("Zone", ["../../x", "0", "-", "X", ""]),
        ("Zone", ["A", "0", "-", "%n", ""]),
        ("Zone", ["A", "0", "-", "X", "2000 #ignored"]),
        ("Rule", ["R", "1930", "max", "external-program", "Nov", "1", "0", "1:00", "D"]),
        ("Rule", ["X\nLink", "1930", "max", "-", "Nov", "1", "0", "1", "D"]),
        ("Link", ["../../somewhere", "A"]),
    ],
)
def test_unsupported_source_is_rejected_before_zic(kind, cells):
    with pytest.raises(ValueError):
        validate(kind, cells)


def test_reject_missing_rows_unavailable_zone_and_ill_typed_inputs(zones, tmp_path):
    with pytest.raises(ValueError, match="absent"):
        zones["2026f"].convert("Europe/Paris", "utc_to_local", ["2026-01-01T12:00Z"])
    for way, times in [
        ("wrong", ["2026-01-01T12:00"]),
        ("local_to_utc", ["2026-01-01T12:00Z"]),
        ("utc_to_local", []),
        ("utc_to_local", ["2026-02-30T01:00Z"]),
        ("utc_to_local", ["2026-01-01T12:00+07:00"]),
    ]:
        with pytest.raises(ValueError):
            zones["2026f"].convert("Cuba", way, times)
    shutil.copytree(DEFAULT / "provenance", tmp_path / "provenance")
    shutil.copytree(DEFAULT / "corpus", tmp_path / "corpus")
    name = tmp_path / "corpus/northamerica-2026f.md"
    name.write_text(name.read_text().replace("| US | 1918 | 1919 | - | Mar | lastSun | 2:00 | 1:00 | D |", ""))
    with pytest.raises(ValueError, match="hash mismatch"):
        Release(tmp_path, "2026f")
    with pytest.raises(ValueError, match="Release is unavailable"):
        Release(DEFAULT, "latest")


def test_receipts_verify_membership_beyond_native_group_hash(tmp_path):
    shutil.copytree(DEFAULT / "provenance", tmp_path / "provenance")
    shutil.copytree(DEFAULT / "corpus", tmp_path / "corpus")
    cert = tmp_path / "provenance/compute-sources.json"
    obj = json.loads(cert.read_text())
    for v in obj["releases"].values():
        v["groups"]["Rule Cuba"] += 1
    cert.write_text(json.dumps(obj))
    with pytest.raises(ValueError, match="Missing or extra group"):
        Release(tmp_path, "2026f")


def test_mcp_exposes_only_requested_local_actions(zones):
    s = TimeServer(DEFAULT, False)
    assert [r["name"] for r in s.tool_list()] == ["search_passages"]
    with pytest.raises(ValueError):
        s.call("convert_time", {})
    s = TimeServer(DEFAULT, True, limit=1)
    assert [r["name"] for r in s.tool_list()] == ["search_passages", "convert_time"]
    good = {
        "release": "2026f",
        "zone": "Australia/LHI",
        "direction": "utc_to_local",
        "timestamps": ["2026-07-15T14:15Z"],
    }
    with pytest.raises(ValueError):
        s.call("convert_time", {**good, "command": "other"})
    packet = s.call("convert_time", good)
    assert all(row["reference"] and row["heading_path"] for row in packet["sources"])
    with pytest.raises(ValueError, match="limit"):
        s.call("search_passages", {"query": "place records"})
