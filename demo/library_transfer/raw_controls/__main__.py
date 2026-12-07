"""Generate neutral packets with the same verified file scope as the nominated comparator."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.scoped.reader import ScopedLibrary

from .engine import ARMS, RawReader


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("fixture", "questions", "output"):
        cli.add_argument("--" + key, required=True, type=Path)
    cli.add_argument("--scope", required=True, choices=("library", "confirmed"))
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--budget", type=int, default=900)
    args = cli.parse_args()
    qs = json.loads(args.questions.read_text())
    assert all(set(q) == {"id", "question"} for q in qs)
    with DenseEncoder(args.cache) as encoder:
        scope = None
        global_index = None
        readers = {}
        try:
            if args.scope == "confirmed":
                metadata = json.loads((args.fixture / "provenance.json").read_text()).get("files", {})
                scope = ScopedLibrary(args.fixture / "corpus", encoder, metadata)
            else:
                global_index = Engine(args.fixture / "corpus", encoder)
            rows = []
            for i, q in enumerate(qs):
                if scope:
                    resolution = scope.resolver.resolve(q["question"])
                    query, doc, why = resolution.query, resolution.document, resolution.reason
                    e = scope.get_engine(doc)
                else:
                    query, doc, why = q["question"], None, "library-wide"
                    e = global_index
                if doc not in readers:
                    readers[doc] = RawReader(e)
                arms = {}
                start = i % len(ARMS)
                for name in ARMS[start:] + ARMS[:start]:
                    v = readers[doc].packet(query, name, args.budget)
                    assert doc is None or all(s["document"] == doc for s in v["sources"])
                    arms[name] = {**v, "searchQuery": query, "resolvedDocument": doc, "resolution": why}
                control = e.packet(query, "structure", args.budget)
                arms["structure"] = {**control, "searchQuery": query, "resolvedDocument": doc, "resolution": why}
                rows.append({**q, "arms": arms})
            args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        finally:
            for r in readers.values():
                r.close()
            if scope:
                scope.close()
            if global_index:
                global_index.close()


if __name__ == "__main__":
    main()
