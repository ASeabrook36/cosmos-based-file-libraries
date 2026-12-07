"""Measure the serving code's actual cold/warm index construction for a local mixed directory."""

import argparse
import json
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from demo.library_transfer.reader import DenseEncoder

from . import html_mixed
from .html_mixed_replay import source_manifest


def costs(index):
    return dict(entries=len(index.vectors), vectorBytes=index.vectors.nbytes, ftsBytes=len(index.db.serialize()))


def measure(root, cache):
    marks = {}

    def timed(fn, label, encoder):
        def run(*args, **kw):
            before = (encoder.inferred, encoder.warm_hits)
            t = perf_counter()
            value = fn(*args, **kw)
            marks[label] = dict(
                seconds=perf_counter() - t,
                inferredTexts=encoder.inferred - before[0],
                cachedTexts=encoder.warm_hits - before[1],
            )
            return value

        return run

    t = perf_counter()
    with DenseEncoder(cache) as encoder, ExitStack() as frames:
        for name, label in (
            ("project", "ordinaryProjection"),
            ("HTMLLibrary", "htmlOriginalsAndLinks"),
            ("install_html", "htmlProjection"),
            ("ScopedLibrary", "commonMixedIndexes"),
            ("HTMLSearch", "extraEndpointScoringIndex"),
        ):
            frames.enter_context(patch.object(html_mixed, name, timed(getattr(html_mixed, name), label, encoder)))
        with html_mixed.mixed_server(root, encoder) as server:
            elapsed = perf_counter() - t
            base = server.engine
            ordinary = {
                k: costs(getattr(base, k))
                for k in ("flat_index", "unit_index", "sec_index", "doc_index", "alias_index")
                if getattr(base, k) is not None
            }
            extra = {}
            if server.html:
                ix = server.html.index
                extra = dict(
                    **costs(ix.parts),
                    originalHtmlEndpoints=len(ix.units),
                    ordinaryCompetitorWindows=len(ix.parts.vectors) - len(ix.units),
                    actualResolvableLinks=len(ix.valid),
                    sharedDestinationCollections=len(ix.members),
                    sharedBlockMemberships=sum(len(x) for x in ix.members.values()),
                    equivalentExpandedPairs=sum(len(ix.members[group]) for _, _, group in ix.valid),
                )
    return dict(
        totalStartupSeconds=elapsed,
        stages=marks,
        ordinaryIndexes=ordinary,
        additionalEndpointIndex=extra,
        sqliteVectorCacheBytes=cache.stat().st_size,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--originals", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="library-mixed-cost-") as tmp:
        cache = Path(tmp) / "vectors.sqlite"
        out = dict(
            originals=source_manifest(a.originals),
            cold=measure(a.originals, cache),
            warm=measure(a.originals, cache),
            method="Two consecutive installs of the actual mixed server, first with an empty local vector cache. "
            "Vector and SQLite FTS bytes omit Python object, parsed HTML tree and original-file storage.",
        )
    with a.output.open("x") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
