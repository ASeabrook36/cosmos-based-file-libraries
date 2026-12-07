import argparse
import json
from pathlib import Path

from demo.library_transfer.propositions.reader import ProofIndex
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary


def main():
    cli = argparse.ArgumentParser(description="Retrieve original exact quotations and baseline source packets.")
    for n in ("fixture", "records", "questions", "out"):
        cli.add_argument("--" + n, required=True, type=Path)
    cli.add_argument("--modes", nargs="+", default=["proof", "anchor", "mix"])
    cli.add_argument("--budgets", type=int, nargs="+", default=[720, 900])
    args = cli.parse_args()
    entries = json.loads(args.records.read_bytes())
    meta = json.loads((args.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder() as enc:
        lib = ScopedLibrary(args.fixture / "corpus", enc, meta)
        indices = {}
        try:
            result = []
            for q in json.loads(args.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Expected neutral questions")
                scope = lib.resolver.resolve(q["question"])
                if scope.document not in indices:
                    indices[scope.document] = ProofIndex(lib.get_engine(scope.document), entries)
                views = {
                    f"{m}{n}": indices[scope.document].packet(scope.query, m, n)
                    for m in args.modes
                    for n in args.budgets
                }
                result.append({**q, "arms": views})
            args.out.write_text(json.dumps(result, indent=2) + "\n")
        finally:
            for index in indices.values():
                index.close()
            lib.close()


if __name__ == "__main__":
    main()
