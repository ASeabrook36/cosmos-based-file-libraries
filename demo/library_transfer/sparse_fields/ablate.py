"""Replay the frozen word-removal test in an isolated binary directory shared only with its raw input."""

import argparse
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import word_ablation
from .field import OUT, PANELS
from .ingest import binary_root


def isolate(panel):
    source = binary_root(panel)
    destination = source / "word-ablation"
    destination.mkdir(exist_ok=True)
    body = destination / "plain.npz"
    if not body.exists():
        body.hardlink_to(source / "plain.npz")
    assert study.filehash(body) == study.filehash(source / "plain.npz")
    # Older runs stored supplemental files next to the four primary indexes. Preserve original bytes and seals.
    extra = OUT / panel / "word-ablation" / "field-lock.json"
    if extra.exists():
        fields = study.read(extra)
        for name in ("printed", "inferred"):
            prior = source / (name + ".npz")
            latest = destination / prior.name
            if prior.exists():
                assert study.filehash(prior) == fields[name]["sha256"]
                if latest.exists():
                    assert study.filehash(latest) == fields[name]["sha256"]
                    # Keep a separate verified prior copy when both locations already contain the same payload.
                    latest = destination / (prior.stem + "-previous.npz")
                    assert not latest.exists() or study.filehash(latest) == fields[name]["sha256"]
                prior.replace(latest)
    return destination


def run(panel, relocate_only=False):
    path = isolate(panel)
    if not relocate_only:
        with patch.object(word_ablation, "binary_root", return_value=path):
            word_ablation.run(panel)
    # The ordinary compiler sees precisely its original inventory regardless of when the ablation runs.
    claimed = study.read(OUT / panel / "installation.json")["fieldHashes"]
    assert {p.name: study.filehash(p) for p in binary_root(panel).glob("*.npz")} == claimed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("--relocate-only", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.relocate_only)
