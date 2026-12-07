"""One read-only local MCP entry point for passage, table and verified edition operations."""

import argparse
from contextlib import contextmanager
from pathlib import Path

from demo.library_transfer.table_mcp.service import opened as opened_tables
from demo.library_transfer.version_mcp.service import EditionServer, Inventory
from fli_demo.section_mcp import Server, serve


class MixedServer(Server):
    def __init__(self, tables, inventory):
        self.tables = tables
        self.editions = EditionServer(inventory)
        self.tools = {**tables.tools, **self.editions.tools}
        self.initialized = self.ready = False
        self.edition_sources = {
            row["document"]: (key, row["sha256"]) for key, series in inventory.series.items() for row in series["rows"]
        }

    def call(self, name, args):
        if name in self.editions.tools:
            return self.editions.call(name, args)
        reply = self.tables.call(name, args)
        if name == "search_library":
            for hit in reply["hits"]:
                source = hit["original"]
                entry = self.edition_sources.get(source["file"])
                if entry and entry[1] == source["revision"]:
                    hit["editionHistory"] = dict(tool="list_versions", arguments=dict(series_id=entry[0]))
        return reply


@contextmanager
def opened(originals, cache=None, manifest=None, pin=None):
    if bool(manifest) != bool(pin):
        raise ValueError("A connector inventory requires both its manifest and its trusted digest")
    root = Path(originals).resolve()
    inventory = Inventory(root, manifest, pin) if manifest else None
    with opened_tables(root, cache) as tables:
        yield MixedServer(tables, inventory) if inventory else tables


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--manifest-sha256")
    args = cli.parse_args()
    with opened(args.originals, args.cache, args.manifest, args.manifest_sha256) as server:
        serve(server)
