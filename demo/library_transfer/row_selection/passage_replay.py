"""Resume the frozen passage comparison with the same canonical JSON form as its saved design."""
import argparse

from demo.library_transfer.eval import study

from . import passage_results, passages


def run(kinds):
    # JSON represents immutable tuples as arrays. Reconstruct the same three budgets before checking the seal.
    original = tuple(passages.BUDGETS)
    saved = study.read(passages.OUT / "design.json")
    assert tuple(saved["budgets"]) == original
    passages.BUDGETS = list(original)
    for kind in kinds:
        passages.run(kind)
        passage_results.summarize(kind)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kinds", nargs="+", choices=("bm25", "rerank128", "hybrid"))
    run(cli.parse_args().kinds)
