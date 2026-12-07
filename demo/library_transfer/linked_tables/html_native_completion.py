"""Resume the frozen trial after retaining nonconforming native protocol attempts."""

import argparse
from pathlib import Path

from demo.library_transfer.compact_usability import product, trial
from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import strict_completion


def run(action, workers):
    study.write_once(
        product.OUT / "strict-source-protocol.json",
        dict(
            handler=study.filehash(Path(strict_completion.__file__)),
            join=study.filehash(Path(__file__)),
            handling="Retain full provider usage and original trace of any rejected empty native inventory discovery. "
            "Use the frozen study's source-only validator and issue the unchanged prompt for its required answer. "
            "No source retrieval or grading methods changed. Archive and charge all excluded attempts.",
        ),
    )
    with strict_completion.source_only(product.OUT):
        trial.run(action, workers)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("live", "verify"))
    p.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    args = p.parse_args()
    run(args.action, args.workers)
