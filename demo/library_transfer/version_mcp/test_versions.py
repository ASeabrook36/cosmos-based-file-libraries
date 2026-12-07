import json
import shutil

import pytest

from .example_files import EXAMPLE
from .replay import run
from .service import EditionServer, Inventory, digest


@pytest.fixture
def example(tmp_path):
    copy = tmp_path / "example"
    shutil.copytree(EXAMPLE, copy)
    path = copy / "connector.json"
    spec = json.loads(path.read_text())

    def load(obj=None, pin=None):
        if obj is not None:
            path.write_text(json.dumps(obj))
        return Inventory(copy / "originals", path, pin or digest(path.read_bytes()))

    return copy, spec, load


def test_stdio_originals():
    assert run()["resultSpansVerified"] == 9


def test_literal_title_and_conflicting_ids(example):
    _, s, load = example
    s["series"][1]["title"] = s["series"][0]["title"].upper()
    inv = load(s)
    out = inv.list_versions(title="  FINANCE ACT   2003 - part 1   ")
    assert out["status"] == "ambiguous_title"
    assert {v["seriesId"] for v in out["matches"]} == {v["id"] for v in s["series"]}
    assert inv.list_versions(series_id=out["matches"][0]["seriesId"])["indexedRevisions"] == 4
    assert inv.list_versions(title="Finance Act 2003")["status"] == "no_verified_series"
    assert inv.list_versions(title="Finance Act 2003 Part 1")["status"] == "no_verified_series"


def test_stale_bytes_including_offpage(example):
    root, s, load = example
    group = s["series"][0]
    inv = load()
    out = inv.list_versions(series_id=group["id"])["revisions"]
    p = root / "originals" / group["revisions"][-1]["document"]
    p.write_bytes(p.read_bytes() + b"extra")
    with pytest.raises(ValueError, match="differ"):
        inv.list_versions(series_id=group["id"], limit=1)
    with pytest.raises(ValueError, match="differ"):
        inv.open_version(out[-1]["address"])


def test_paging_new_ingest_and_address_stability(example):
    root, s, load = example
    inv = load()
    original = inv.list_versions(series_id=s["series"][0]["id"], limit=1)
    addr = original["revisions"][0]["address"]
    s["series"].pop()
    moved = s["series"][0]["revisions"][0]
    (root / "originals" / moved["document"]).rename(root / "originals" / "relocated.md")
    moved.update(document="relocated.md", observedAt="2026-12-06T20:00:00Z")
    updated = load(s)
    reopened = updated.open_version(addr)
    assert reopened["revision"]["address"] == addr and reopened["revision"]["document"] == "relocated.md"
    with pytest.raises(ValueError, match="inventory_revision"):
        updated.list_versions(
            series_id=original["seriesId"], offset=1, inventory_revision=original["inventoryRevision"]
        )
    s["libraryId"] = "separate-authorized-library"
    with pytest.raises(ValueError, match="Unknown revision address"):
        load(s).open_version(addr)


def test_sha_connector_and_source_bounds(example):
    _, s, load = example
    with pytest.raises(ValueError, match="trusted SHA"):
        load(pin="0" * 64)
    r = s["series"][0]["revisions"][0]
    r["headerLines"] = [2, 2]
    with pytest.raises(ValueError, match="Empty original header"):
        load(s)
    r["headerLines"] = [0, 1]
    with pytest.raises(ValueError, match="header line range"):
        load(s)


def test_duplicates_and_links(example):
    root, s, load = example
    orig = s["series"][0]["revisions"]
    orig.append(dict(orig[0]))
    with pytest.raises(ValueError, match="Duplicate"):
        load(s)
    orig.pop()
    target = root / "originals" / orig[0]["document"]
    alias = root / "originals" / "alias.md"
    alias.symlink_to(target)
    orig[0]["document"] = "alias.md"
    with pytest.raises(ValueError, match="Symbolic"):
        load(s)
    orig[0]["document"] = "../escape.md"
    with pytest.raises(ValueError, match="relative"):
        load(s)


def test_undated_labels_remain_distinct_and_order_explicit(example):
    _, s, load = example
    rows = s["series"][0]["revisions"]
    rows[0].update(versionLabel="lts", sourceEditionDate=None, observedAt="2026-01-01T10:00:00+00:00")
    rows[1].update(versionLabel="lts", sourceEditionDate=None, observedAt=None)
    inv = load(s)
    out = inv.list_versions(series_id=s["series"][0]["id"])
    assert out["order"] == "connector revision ID (lexical)"
    editions = [r for r in out["revisions"] if r["versionLabel"] == "lts"]
    assert len(editions) == 2 and editions[0]["address"] != editions[1]["address"]
    assert all(r["sourceEditionDate"] is None for r in editions)
    assert all(r["observedAt"] is None for r in editions[1:])


def test_tool_arguments(example):
    _, _, load = example
    server = EditionServer(load())
    for args in [
        {},
        {"title": "hello", "document": "reading-note.txt"},
        {"title": "foo", "limit": True},
        {"title": "foo", "extra": None},
        {"title": ""},
        {"document": "../elsewhere"},
        {"document": "/tmp/testing"},
    ]:
        with pytest.raises(ValueError):
            server.call("list_versions", args)
    group = server.call("list_versions", {"title": "Finance Act 2003 - Part 1"})
    addr = group["revisions"][0]["address"]
    for args in [{"address": addr, "max_chars": -1}, {"address": addr, "start_char": 10**12}, {"address": addr + "x"}]:
        with pytest.raises(ValueError):
            server.call("open_version", args)
    assert server.call("open_version", {"address": addr, "start_char": 0, "max_chars": 1})["text"] == "#"
