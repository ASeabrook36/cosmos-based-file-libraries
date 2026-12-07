"""Measure only the native worksheet catalog and field matching structures added to an existing index."""

import argparse
import json
import tempfile
from pathlib import Path
from time import perf_counter_ns

from benchmark_flat_tabular import describe, original_subset

from fli_demo.flat_tabular_rows import NativeRows
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.tabular_library_mcp import container_aliases


def profile(corpus, rounds):
    existing = IndexedServer(corpus)
    timings = []
    for attempt in range(rounds + 1):
        start = perf_counter_ns()
        catalog = NativeRows(existing)
        aliases = container_aliases(catalog, existing)
        elapsed = (perf_counter_ns() - start) / 1e6
        size = {
            "flatWorksheets": len(catalog.sheets),
            "normalizedLocalities": len(catalog.locations),
            "localityRowPostings": sum(map(len, catalog.locations.values())),
            "identifierAliases": len(aliases),
        }
        del aliases, catalog
        if attempt == 0:
            expected = size
        else:
            assert expected == size
            timings.append(round(elapsed, 5))
    return {"directAdditionalBuildMs": describe(timings), "runsMs": timings, **expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=30)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fli-flat-profile-") as private:
        five, _ = original_subset(args.corpus, Path(private) / "five", args.originals)
        results = {name: profile(c, args.rounds) for name, c in [("five", five), ("mixed54", args.corpus)]}
    result = {
        "method": (
            "Time only NativeRows(existing) and container_aliases(catalog, existing) after the ordinary "
            "frozen index is built. Each repetition constructs a new catalog from its verified files. "
            "One preliminary repetition warms the operating-system file cache. Local process only."
        ),
        "corpora": results,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
