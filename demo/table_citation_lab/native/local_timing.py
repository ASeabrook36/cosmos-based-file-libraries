"""Measure local reader startup and warm search time separately from hosted answer generation."""

import argparse
import random
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from demo.table_citation_lab.native import prepare
from fli_demo.compact_table_citations_mcp import CitationAliases
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.native_table_citations_sparse import SparseNativeTableCitationServer
from fli_demo.tabular_library_mcp import TabularServer


def measure(fixture, treatments):
    setup = {arm: [] for arm in treatments}
    timings = {arm: [] for arm in treatments}
    questions = prepare.read(fixture / "questions.json")
    rng = random.Random(1206)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "published"
        original = fixture / "originals"
        build(original, root)
        for _ in range(5):
            names = list(treatments)
            rng.shuffle(names)
            servers = {}
            try:
                for arm in names:
                    reader = treatments[arm]
                    before = perf_counter_ns()
                    args = (root / "corpus",) if reader is TabularServer else (root / "corpus", original)
                    servers[arm] = reader(*args)
                    setup[arm].append((perf_counter_ns() - before) / 1e6)
                shuffled = questions[:]
                rng.shuffle(shuffled)
                for q in shuffled:
                    rng.shuffle(names)
                    for arm in names:
                        server = servers[arm]
                        if hasattr(server, "citation_aliases"):
                            server.citation_aliases = CitationAliases(server.citation_aliases.reserved)
                        before = perf_counter_ns()
                        server.call("search_passages", {"query": q["question"]})
                        timings[arm].append((perf_counter_ns() - before) / 1e6)
            finally:
                for server in servers.values():
                    if hasattr(server, "close"):
                        server.close()
                    else:
                        server.library.db.close()
                        if server.grid:
                            server.grid.db.close()
    return {
        arm: {
            "startupMedianMs": round(median(setup[arm]), 3),
            "searchMedianMs": round(median(timings[arm]), 3),
            "startupSamples": len(setup[arm]),
            "searchSamples": len(timings[arm]),
        }
        for arm in treatments
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    for suffix, arms in [
        ("", {"current": TabularServer, "linked": NativeTableCitationServer}),
        ("sparse", {"dense": NativeTableCitationServer, "sparse": SparseNativeTableCitationServer}),
    ]:
        result = measure(prepare.HERE / suffix, arms)
        out = prepare.RECORD / suffix / "local-timing.json"
        if args.save:
            if out.exists():
                raise FileExistsError(out)
            prepare.save(out, result)
        print(suffix or "original", result)
