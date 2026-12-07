import argparse
import json
from pathlib import Path

from demo.library_transfer.page_layout.reader import Page
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import DocumentEngine


def main():
    cli = argparse.ArgumentParser(
        description="Compile physical layouts and produce source-bound reading views for selected pages."
    )
    for k in ("fixture", "questions", "out"):
        cli.add_argument("--" + k, type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    a = cli.parse_args()
    scope = json.loads((a.fixture / "scope.json").read_bytes())
    pos = json.loads((a.fixture / "geometry.json").read_bytes())
    result = []
    with DenseEncoder(a.cache) as enc:
        for q in json.loads(a.questions.read_bytes()):
            if set(q) != {"id", "question"}:
                raise ValueError("Neutral question required")
            doc = scope[q["id"]]
            e = DocumentEngine(a.fixture / "corpus", enc, doc)
            page = Page(e, doc, pos[doc])
            try:
                views = {arm: e.packet(q["question"], arm) for arm in ("flat", "nearby")}
                for mode in ("layout", "serial"):
                    for cap in (500, 900):
                        views[mode + str(cap)] = page.packet(q["question"], mode, cap)
                result.append({**q, "arms": views})
            finally:
                page.close()
                e.close()
    a.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
