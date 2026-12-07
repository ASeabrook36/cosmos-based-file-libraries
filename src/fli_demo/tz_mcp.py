"""Optional local IANA release computations alongside ordinary source-context search."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from fli_demo.section_mcp import Server, serve
from fli_demo.source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary
from fli_demo.tz_compute import Compiled
from fli_demo.tz_source import Release, require

FIELDS = {
    "release": {"type": "string", "description": "An exact available IANA release such as 2026f."},
    "zone": {"type": "string", "description": "A canonical region name or an exact alias from the release."},
    "direction": {"type": "string", "enum": ["utc_to_local", "local_to_utc"]},
    "timestamps": {
        "type": "array",
        "minItems": 1,
        "maxItems": 12,
        "items": {"type": "string"},
        "description": "One or more ISO timestamps YYYY-MM-DDTHH:MM[:SS] in the selected direction.",
    },
}
DEFAULT = Path(__file__).resolve().parents[2] / "demo/source_context/libraries/iana"


class TimeServer(Server):
    def __init__(self, study, compute, zic="zic", limit=None):
        self.study = study
        self.zic = zic
        self.releases = {}
        self.allowance = limit
        super().__init__(ContextLibrary(study / "corpus", "context"))
        _, props, required = self.tools["search_passages"]
        self.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
        self.sections_by_line = {
            (s.document.name, n): s for s in self.library.sections.values() for n in range(s.start, s.end + 1)
        }
        if compute:
            self.tools["convert_time"] = (
                "Compute UTC offsets and local times, or all possible UTC instants for a local wall clock, "
                "using only the identified release's original Zone, Rule and Link rows. Reports gaps and folds. "
                "Cite the returned original source lines. Use passage search for other source questions.",
                FIELDS,
                list(FIELDS),
            )

    def call(self, name, args):
        if self.allowance == 0:
            raise ValueError("Retrieval limit reached for this session")
        if name == "convert_time":
            require(
                name in self.tools and isinstance(args, dict) and args.keys() == FIELDS.keys(),
                "Invalid conversion fields",
            )
            version = args["release"]
            require(isinstance(version, str), "An explicit release is required")
            if version not in self.releases:
                self.releases[version] = Compiled(Release(self.study, version), self.zic)
            data = self.releases[version].convert(args["zone"], args["direction"], args["timestamps"])
            sources = []
            for span in data["sources"]:
                doc, first, last = span["document"], span["start_line"], span["end_line"]
                while first <= last:
                    section = self.sections_by_line[doc, first]
                    end = min(section.end, last)
                    sources.append(section.evidence(first, end))
                    first = end + 1
            data["sources"] = sources
        else:
            data = super().call(name, args)
        if self.allowance is not None:
            self.allowance -= 1
        return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, default=DEFAULT)
    p.add_argument("--search-only", action="store_true")
    p.add_argument("--zic", default="zic")
    p.add_argument("--max-calls", type=int)
    p.add_argument("--request", type=json.loads, help="Evaluate one JSON convert_time request and print the receipt")
    a = p.parse_args()
    if a.max_calls is not None and a.max_calls < 1:
        p.error("--max-calls must be positive")
    server = TimeServer(a.study, not a.search_only, a.zic, a.max_calls)
    if a.request is not None:
        print(json.dumps(server.call("convert_time", a.request), indent=2))
    else:
        serve(server)


if __name__ == "__main__":
    main()
