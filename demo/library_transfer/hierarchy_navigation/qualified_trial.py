"""Run the versioned source-only parser correction and preserve the initial diagnostic exactly."""

import argparse
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import parity, prepare, qualified, results, trial

OUT = study.root_for("hierarchy-navigation-qualified")


def seal():
    existing = prepare.OUT
    correction = OUT / "source-parser-correction.json"
    if not correction.exists():
        assert not list((existing / "sessions").rglob("receipt.json"))
        assert not list((OUT / "sessions").rglob("receipt.json"))
    source = {
        str(p.relative_to(study.ROOT)): study.filehash(p)
        for p in (Path(qualified.__file__), Path(__file__), prepare.HERE / "qualified-protocol.md")
    }
    study.write_once(
        correction,
        {
            "initialProtocol": study.filehash(existing / "freeze.json"),
            "sourceSelection": study.filehash(prepare.fixture.OUT / "selection.json"),
            "correction": source,
            "basis": "Before native answering, a seeded check of eight original "
            "offered headings found two PDF paragraph continuations accepted as numbered headings. "
            "Retain the initial packet diagnostic; filter ambiguous numbering, sentence continuations and "
            "spaced display lettering. Freeze all corrected offerings before dispatch. The later independent "
            "boundary audit is evaluative and never changes a returned range.",
        },
    )


def main(action, workers):
    seal()
    with patch.object(prepare, "OUT", OUT):
        if action == "prepare":
            with patch.object(prepare.reader, "File", qualified.File):
                prepare.prepare()
        elif action == "stdio":
            parity.check()
        elif action in ("live", "verify"):
            if not (OUT / "mcp-parity.json").exists():
                raise RuntimeError("Verify real MCP source/cost parity before dispatch")
            trial.run(workers, action == "live")
        else:
            results.render(results.summarize())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "stdio", "live", "verify", "report"))
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = cli.parse_args()
    main(args.action, args.workers)
