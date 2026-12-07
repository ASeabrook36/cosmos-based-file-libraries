import argparse
import json
import time
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.title_links.reader import Links


def main():
    c = argparse.ArgumentParser()
    for a in ("corpus", "questions", "out"):
        c.add_argument("--" + a, type=Path, required=True)
    args = c.parse_args()
    with DenseEncoder() as enc:
        e = Engine(args.corpus, enc)
        start = time.perf_counter()
        links = Links(e)
        elapsed = time.perf_counter() - start
        try:
            result = []
            for q in json.loads(args.questions.read_bytes()):
                assert set(q) == {"id", "question"}
                result.append(
                    {
                        **q,
                        "arms": {a: e.packet(q["question"], a) for a in ("flat", "nearby", "structure")}
                        | {a: links.packet(q["question"], a) for a in ("named", "linked")},
                    }
                )
            args.out.write_text(json.dumps(result, indent=2) + "\n")
            print(
                e.stats["documents"],
                "documents",
                len(links.edges),
                "title references",
                round(elapsed, 2),
                "additional local build seconds",
            )
        finally:
            links.close()
            e.close()


if __name__ == "__main__":
    main()
