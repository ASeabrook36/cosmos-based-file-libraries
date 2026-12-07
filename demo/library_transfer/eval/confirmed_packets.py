"""Compile the preselected comparison with true file-local ranks for all arms when a name resolves."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("fixture", "questions", "out"):
        cli.add_argument("--" + arg, required=True, type=Path)
    a = cli.parse_args()
    metadata = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder() as enc:
        library = ScopedLibrary(a.fixture / "corpus", enc, metadata)
        try:
            items = []
            for i, q in enumerate(json.loads(a.questions.read_bytes())):
                assert set(q) == {"id", "question"}
                arms = ["flat", "nearby", "structure"]
                arms = arms[i % 3 :] + arms[: i % 3]
                items.append({**q, "arms": {arm: library.packet(q["question"], arm, 900) for arm in arms}})
            a.out.write_text(json.dumps(items, indent=2) + "\n")
        finally:
            library.close()


if __name__ == "__main__":
    main()
