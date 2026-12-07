"""Run all source readers inside the same selected original file for each LongBench question."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.longform.layout import LayoutIndex
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import DocumentEngine, Resolver


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "questions", "out", "stats"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--cache", type=Path)
    a = c.parse_args()
    metadata = json.loads((a.fixture / "provenance.json").read_bytes())["files"]
    titles = {}
    for fn in metadata:
        with (a.fixture / "corpus" / fn).open() as file:
            titles[fn] = file.readline().strip().removeprefix("# ")
    resolve = Resolver(titles, metadata)
    result = []
    stats = []
    with DenseEncoder(a.cache) as enc:
        for q in json.loads(a.questions.read_bytes()):
            if set(q) != {"id", "question"}:
                raise ValueError("Neutral questions only")
            scope = resolve.resolve(q["question"])
            if scope.document is None:
                raise ValueError("Expected an explicitly selected source")
            e = DocumentEngine(a.fixture / "corpus", enc, scope.document)
            raw = RawReader(e)
            layout = LayoutIndex(e)
            try:
                loc = scope.query
                views = {arm: e.packet(loc, arm) for arm in ("flat", "nearby", "structure")}
                views.update({arm: raw.packet(loc, arm) for arm in ("raw425", "raw425_neighbor", "raw_multiscale")})
                views.update({arm: layout.packet(loc, arm) for arm in ("reflow", "layout", "protected")})
                result.append({**q, "arms": views})
                stats.append({"id": q["id"], **layout.stats})
            finally:
                layout.close()
                raw.close()
                e.close()
            print(q["id"], "indexed", flush=True)
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    a.stats.write_text(json.dumps(stats, indent=2) + "\n")


if __name__ == "__main__":
    main()
