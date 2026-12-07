"""The optional reading line preserves source authority, region, expiry, and the default read."""

import pytest

from demo.library_transfer.linked_tables.html_mixed_replay import MixedClient


def test_override_stays_in_original_region_and_keeps_default(tmp_path):
    root = tmp_path / "lib"
    root.mkdir()
    source = root / "manual.md"
    source.write_text(
        "# Local manual\n## Copper berths\n"
        + "\n".join(f"Dock line {i}: copper light." for i in range(24))
        + "\n## Other\nNine lamps.\n"
    )
    cache = tmp_path / "vectors.sqlite"

    def connect():
        client = MixedClient(root, cache, full_tools=False)
        client.command[2] = "demo.library_transfer.linked_tables.html_flexible"
        return client

    with connect() as rpc:
        spec = next(s for s in rpc.request("tools/list")["tools"] if s["name"] == "open_result")
        assert (
            "anchor_line" in spec["inputSchema"]["properties"] and "anchor_line" not in spec["inputSchema"]["required"]
        )
        got = rpc.call("search_library", query="copper berths and dock lights", max_tokens=160)
        item = next(o for o in got["openings"] if o["kind"] == "nearby")
        ref = item["ref"]
        before = rpc.call("open_result", ref=ref, max_tokens=160)
        override = rpc.call("open_result", ref=ref, anchor_line=22, max_tokens=160)
        assert any(a <= 22 <= b for a, b in override["ranges"])
        assert override["nativeLocations"] and override["original"] == before["original"]
        assert rpc.call("open_result", ref=ref, max_tokens=160) == before
        for value in (True, -2, 900, "22"):
            with pytest.raises(ValueError):
                rpc.call("open_result", ref=ref, anchor_line=value)
        with pytest.raises(ValueError):
            rpc.call("open_result", ref=ref, anchor_line=22, document="other.md")
        source.write_text("Revised edition.\n")
        with pytest.raises(ValueError, match="changed"):
            rpc.call("open_result", ref=ref, anchor_line=22)
    with connect() as fresh:
        with pytest.raises(ValueError, match="expired"):
            fresh.call("open_result", ref=ref, anchor_line=1)
