"""Serve compact original-file references with an optional line within the referenced source region."""

import argparse
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder
from fli_demo.section_mcp import serve

from .html_compact import CompactMixed
from .html_production import production_server


class FlexibleCompact(CompactMixed):
    def __init__(self, reader):
        super().__init__(reader)
        description, fields, required = self.tools["open_result"]
        self.tools["open_result"] = (
            description + " For a nearby, section or table reference, optionally choose a displayed reading-view "
            "anchor_line within that reference's line interval. Plain-text views use original line numbers. "
            "Other formats return the corresponding native locations.",
            {**fields, "anchor_line": {"type": "integer", "minimum": 1}},
            required,
        )

    def register(self, method, args, kind, doc, location=""):
        if method == "open_evidence":
            region = self.reader.maps[args["document"]].regions[args["handle"]]
            start = region.headers[-1] + 2 if region.kind == "table" else region.start
            location = f"{location} (L{start}–L{region.end})"
        return super().register(method, args, kind, doc, location)

    def open(self, args):
        if not isinstance(args, dict) or "anchor_line" not in args:
            return super().open(args)
        if set(args) - {"ref", "anchor_line", "max_tokens"} or not isinstance(args.get("ref"), str):
            raise ValueError("Use a displayed source reference, anchor_line and optional max_tokens")
        target = self.refs.get(args["ref"])
        if target is None:
            raise ValueError("Unknown or expired session opening reference")
        method, bound = target
        if method != "open_evidence":
            raise ValueError("A line override applies only to a nearby, section or table reference")
        line = args["anchor_line"]
        if type(line) is not int or line < 1:
            raise ValueError("Expected a positive reading-view line")
        request = {**bound, "anchor_line": line}
        if "max_tokens" in args:
            request["max_tokens"] = args["max_tokens"]
        # Keep the authority, source revision and region from the original session reference.
        data = self.reader.call(method, request)
        meta = {k: v for k, v in data.items() if k != "evidence"}
        return self.message(data["evidence"] + "\nOriginal: " + self.native_locations(data), [], meta)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", required=True, type=Path)
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--allow-file", action="append")
    args = cli.parse_args()
    with DenseEncoder(args.cache) as enc, production_server(args.originals, enc, args.allow_file) as reader:
        serve(FlexibleCompact(reader))


if __name__ == "__main__":
    main()
