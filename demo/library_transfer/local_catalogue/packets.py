"""Compute the matched local question-expansion controls with original source provenance only."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.local_catalogue.reader import LocalIndex
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ["fixture", "ingest", "questions", "out", "stats"]:
        cli.add_argument("--" + n, type=Path, required=True)
    a = cli.parse_args()
    inp = json.loads((a.ingest / "input.json").read_bytes())
    queries = json.loads((a.ingest / "queries.json").read_bytes())["items"]
    meta = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder() as enc:
        lib = ScopedLibrary(a.fixture / "corpus", enc, meta)
        indexes = {}
        try:
            out = []
            for q in json.loads(a.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Expected only neutral question")
                scope = lib.resolver.resolve(q["question"])
                if scope.document not in indexes:
                    indexes[scope.document] = LocalIndex(lib.get_engine(scope.document), inp, queries)
                idx = indexes[scope.document]
                views = {
                    k: idx.packet(scope.query, k) for k in ("rawQuery", "rawQueryNear", "localQuery", "localLinked")
                }
                out.append({**q, "arms": views})
            a.out.write_text(json.dumps(out, indent=2) + "\n")
            a.stats.write_text(json.dumps({str(k): idx.stats for k, idx in indexes.items()}, indent=2) + "\n")
        finally:
            for idx in indexes.values():
                idx.close()
            lib.close()


if __name__ == "__main__":
    main()
