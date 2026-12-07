from copy import deepcopy
from types import SimpleNamespace

from demo.library_transfer.adaptive_mcp.service import MixedServer


class SearchOnly:
    tools = {"search_library": ("Find passages", {}, [])}

    def __init__(self, hits):
        self.hits = hits

    def call(self, name, args):
        return {"hits": deepcopy(self.hits), "evidence": "Original search response"}


def test_only_same_original_revision_gets_edition_history():
    inventory = SimpleNamespace(series={"s": {"rows": [{"document": "r.md", "sha256": "correct"}]}})

    def hit(filename, revision):
        return {"original": {"file": filename, "revision": revision}, "offers": [{"kind": "nearby"}]}

    original = [hit("r.md", "correct"), hit("r.md", "old"), hit("ordinary.txt", "correct")]
    original[0]["tableCalculations"] = [{"source": "A"}]
    server = MixedServer(SearchOnly(original), inventory)
    result = server.call("search_library", {})
    assert result["evidence"] == "Original search response"
    assert result["hits"][0]["editionHistory"] == {"tool": "list_versions", "arguments": {"series_id": "s"}}
    assert result["hits"][0]["tableCalculations"] == original[0]["tableCalculations"]
    assert result["hits"][1:] == original[1:]


def test_registered_tools_delegate_version_operations_to_the_connector():
    inv = SimpleNamespace(
        series={}, list_versions=lambda document: {"status": "no_verified_series", "document": document}
    )
    server = MixedServer(SearchOnly([]), inv)
    assert set(server.tools) == {"search_library", "list_versions", "open_version"}
    assert server.call("list_versions", {"document": "notes.txt"}) == {
        "status": "no_verified_series",
        "document": "notes.txt",
    }
