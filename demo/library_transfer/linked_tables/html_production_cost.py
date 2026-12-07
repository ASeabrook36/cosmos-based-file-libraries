"""Measure the cold and warm production installation beside the frozen original-file server."""

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

from demo.library_transfer.reader import DenseEncoder

from .html_cost import costs
from .html_mixed import mixed_server
from .html_mixed_replay import source_manifest
from .html_production import production_server

SERVERS = {"production": production_server, "frozen": mixed_server}
INDEXES = ("flat_index", "unit_index", "sec_index", "doc_index", "alias_index")


def measure(root, build, cache):
    started = perf_counter()
    with DenseEncoder(cache) as enc, build(root, enc) as reader:
        seconds = perf_counter() - started
        indexes = {k: costs(i) for k in INDEXES if (i := getattr(reader.engine, k, None)) is not None}
        if reader.html and (index := getattr(reader.html.index, "parts", None)) is not None:
            indexes["html_endpoints"] = costs(index)
        result = dict(
            seconds=seconds,
            actualNewEmbeddings=enc.inferred,
            cacheHits=enc.warm_hits,
            encoderSeconds=enc.elapsed,
            indexes=indexes,
            vectorSlots=sum(v["entries"] for v in indexes.values()),
            denseBytes=sum(v["vectorBytes"] for v in indexes.values()),
            ftsBytes=sum(v["ftsBytes"] for v in indexes.values()),
            declaredLinks=dict(Counter(e.status for e in reader.adapter.links)),
            rankableLinks=len(reader.html.index.valid) if "html_endpoints" in indexes else 0,
            sourceFileCount=len(reader.by_original),
        )
    result["embeddingCacheBytes"] = cache.stat().st_size
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--linked", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name, root, first in (("public", args.public, "production"), ("linked", args.linked, "frozen")):
        dest = args.output / f"cost-{name}.json"
        manifest = source_manifest(root)
        if dest.exists():
            assert json.loads(dest.read_text())["sources"] == manifest
            continue
        other = "production" if first == "frozen" else "frozen"
        result = dict(
            sources=manifest, files=len(manifest), sourceBytes=sum((root / f).stat().st_size for f in manifest)
        )
        result["order"] = [(first, "cold"), (other, "cold"), (other, "warm"), (first, "warm")]
        with tempfile.TemporaryDirectory(prefix="library-production-cost-") as tmp:
            for mode, state in result["order"]:
                item = measure(root, SERVERS[mode], Path(tmp) / (mode + ".sqlite"))
                result[mode + "_" + state] = item
                print(name, mode, state, round(item["seconds"], 2), item["actualNewEmbeddings"], flush=True)
        with dest.open("x") as file:
            json.dump(result, file, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
