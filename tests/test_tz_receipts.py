import shutil

import pytest

from fli_demo.tz_mcp import DEFAULT
from fli_demo.tz_receipts import ReceiptServer, resolve_answer


@pytest.fixture(scope="module")
def server():
    if not shutil.which("zic"):
        pytest.skip("A local zic executable is needed for the time-library tests")
    return ReceiptServer(DEFAULT, True, limit=None)


def run(server, zone, stamps, direction="utc_to_local", release="2026f"):
    return server.call("convert_time", {"release": release, "zone": zone, "direction": direction, "timestamps": stamps})


def test_source_receipts_bound_to_each_instant_and_original_data(server):
    stamps = ["2026-01-15T00:00Z", "2026-07-15T00:00Z"]
    data = run(server, "Australia/LHI", stamps)
    compiled = server.releases["2026f"]
    results = data["calculation"]["results"]
    assert results[0]["citeResult"] != results[1]["citeResult"]
    natives = {(r.file, r.line): r for r in compiled.release.records}
    for stamp, item in zip(stamps, results, strict=True):
        singleton = run(server, "Australia/LHI", [stamp])
        assert singleton["calculation"]["results"][0] == item
        tag = item["citeResult"][1:-1]
        assert data["resultSources"][tag] == singleton["resultSources"][tag]
        rows = data["resultSources"][tag]
        assert {s["kind"] for s in rows} == {"Link", "Zone", "Rule"}
        for s in rows:
            doc, loc = s["citation"].split(":L", 1)
            a, b = map(int, loc.split("-L"))
            row = natives[doc, a]
            assert a == b and (row.original, row.kind) == (s["upstreamLine"], s["kind"])
            assert s["sourceSHA256"] == compiled.release.files[doc]
    assert {r["citation"] for r in data["resultSources"][results[0]["citeResult"][1:-1]] if r["kind"] == "Rule"} != {
        r["citation"] for r in data["resultSources"][results[1]["citeResult"][1:-1]] if r["kind"] == "Rule"
    }


def test_fold_gap_version_and_exact_placement(server):
    p = run(server, "Australia/Sydney", ["2026-04-05T02:15", "2026-10-04T02:15"], "local_to_utc")
    a, b = p["calculation"]["results"]
    assert a["status"] == "fold" and b["status"] == "gap" and len(a["utcCandidates"]) == 2 and not b["utcCandidates"]
    for item in (a, b):
        assert len([r for r in p["resultSources"][item["citeResult"][1:-1]] if r["kind"] == "Rule"]) == 2
    first = run(server, "America/Havana", ["2026-11-01T07:00Z"], release="2026e")
    second = run(server, "America/Havana", ["2026-11-01T07:00Z"])
    e = first["calculation"]["results"][0]["citeResult"]
    f = second["calculation"]["results"][0]["citeResult"]
    assert e != f
    text = f"An intentionally wrong claim {f}. Second claim lacks a citation."
    actual, used, issue = resolve_answer(text, [first, second, p])
    assert used == [f[1:-1]] and not issue
    assert "northamerica-2026f" in actual and "2026e" not in actual and "australasia" not in actual
    assert actual.startswith("An intentionally wrong claim ") and actual.endswith(". Second claim lacks a citation.")
    for other in [e, "[tzr-ffffffffffffffff]", "tzr-incorrect"]:
        assert resolve_answer(other, [second])[2]


def test_both_modes_offer_identical_tools_and_ordinary_originals(server):
    control = ReceiptServer(DEFAULT, False)
    assert server.tool_list() == control.tool_list()
    q = {"query": "2026f Pacific/Chatham country code coordinates"}
    assert server.call("search_passages", q) == control.call("search_passages", q)
    d = run(control, "America/Havana", ["2026-11-01T07:00Z"])
    assert "resultSources" not in d and "citeResult" not in d["calculation"]["results"][0]


def test_tampered_result_and_extraneous_handle_fail_closed(server):
    from copy import deepcopy

    packet = run(server, "Australia/Sydney", ["2026-01-15T00:00Z"])
    handle = packet["calculation"]["results"][0]["citeResult"]
    mutated = deepcopy(packet)
    mutated["calculation"]["results"][0]["utcOffsetSeconds"] = 1800
    with pytest.raises(ValueError, match="differ from receipt"):
        resolve_answer(handle, [mutated])
    mutated = deepcopy(packet)
    mutated["resultSources"][handle[1:-1]].pop()
    with pytest.raises(ValueError, match="differ from receipt"):
        resolve_answer(handle, [mutated])
    mutated = deepcopy(packet)
    mutated["resultSources"]["tzr-0000000000000000"] = []
    with pytest.raises(ValueError, match="does not belong"):
        resolve_answer(handle, [mutated])
