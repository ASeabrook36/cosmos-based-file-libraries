"""Verify the sealed blind grades using the captured library identity in any checkout."""

import argparse
import sys
from pathlib import Path

import capture
import grade

from fli_demo.verified_answer import present_answer


def originals(path):
    return {p.name: capture.sha(p) for p in path.glob("*.md")}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, help="Optional relocated copy of the sealed Markdown files")
    corpus = cli.parse_args().corpus or capture.corpus()
    capture.freeze()
    if originals(corpus) != originals(capture.corpus()):
        raise ValueError("Relocated originals differ from the sealed files")

    # A library's logical identity is part of the binding hash. The historical
    # CLI used its absolute default, even if those same bytes now live elsewhere.
    def reopen(_local_corpus, trace, *, verified):
        binding = trace["tableCitations"]["binding"]
        library = binding["library"] if binding else None
        return present_answer(corpus, trace, library_id=library, verified=verified)

    grade.present_answer = reopen
    sys.argv = [sys.argv[0], "--events"]
    grade.main()


if __name__ == "__main__":
    main()
