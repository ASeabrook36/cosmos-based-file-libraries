"""Compile held-out packets from a model fitted exclusively on archived development sources."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.fusion.reader import Fusion
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "questions", "model", "out"):
        cli.add_argument("--" + n, type=Path, required=True)
    cli.add_argument("--budgets", type=int, nargs="+", default=[720, 900])
    args = cli.parse_args()
    fitted = json.loads(args.model.read_bytes())
    meta = json.loads((args.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder() as enc:
        library = ScopedLibrary(args.fixture / "corpus", enc, meta)
        models = {}
        try:
            rows = []
            for q in json.loads(args.questions.read_bytes()):
                assert set(q) == {"id", "question"}
                scope = library.resolver.resolve(q["question"])
                if scope.document not in models:
                    models[scope.document] = Fusion(library.get_engine(scope.document))
                m = models[scope.document]
                arms = {}
                for kind in ("raw", "structure"):
                    for policy in ("ranked", "protected"):
                        for n in args.budgets:
                            arms[f"{kind}-{policy}-{n}"] = m.packet(scope.query, fitted[kind], policy, n)
                rows.append({**q, "arms": arms})
            args.out.write_text(json.dumps(rows, indent=2) + "\n")
        finally:
            for m in models.values():
                m.close()
            library.close()


if __name__ == "__main__":
    main()
