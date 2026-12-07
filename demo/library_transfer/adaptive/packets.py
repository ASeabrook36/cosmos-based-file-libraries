import argparse
import json
from collections import Counter
from pathlib import Path

from demo.library_transfer.adaptive.reader import LibraryReader
from demo.library_transfer.reader import DenseEncoder


def main():
    p = argparse.ArgumentParser(description="Generate baseline and adaptive packets for neutral questions.")
    for n in ("fixture", "questions", "out"):
        p.add_argument("--" + n, type=Path, required=True)
    a = p.parse_args()
    metadata = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder() as enc:
        engine = LibraryReader(a.fixture / "corpus", enc, metadata)
        try:
            results = []
            for q in json.loads(a.questions.read_bytes()):
                assert set(q) == {"id", "question"}
                arms = {arm: engine.library.packet(q["question"], arm) for arm in ("flat", "nearby", "structure")}
                arms["adaptive"] = engine.packet(q["question"])
                results.append({**q, "arms": arms})
            a.out.write_text(json.dumps(results, indent=2) + "\n")
            print(Counter(r["arms"]["adaptive"]["route"] for r in results))
        finally:
            engine.close()


if __name__ == "__main__":
    main()
