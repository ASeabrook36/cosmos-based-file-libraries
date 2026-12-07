"""Run the actual local MCP reader and replay every selection against its sealed source and price."""

import argparse
import importlib
import sys
from contextlib import contextmanager
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import prepare, reader
from .ranges import Originals

# The established native MCP recorder was originally invoked as a script.
sys.path.insert(0, str(study.HERE))
sys.modules.setdefault("study", study)
interactive = importlib.import_module("interactive")


@contextmanager
def bank(_design, live):
    yield prepare.OUT / "option-bank.json" if live else None


def visible(answer, question):
    arm = answer["arm"]
    assert study.qc.digest(prepare.prompt(question, arm).encode()) == answer["promptSHA256"]
    return "\n\n".join([question[arm]["text"], *[r["packet"]["text"] for r in answer["followups"]]])


def verify_choices():
    out = prepare.OUT
    _, rows = study.verify_seal(out)
    stored = study.read(out / "option-bank.json")
    orig = Originals(study.ROOT / stored["corpus"], stored["documents"])
    for row in study.read(out / "answers.json"):
        q, arm = row["id"], row["arm"]
        bound = stored["queries"][q]
        spent = rows[q][arm]["tokens"]
        assert row["followupCalls"] == len(row["followups"]) <= 2
        seen = set()
        for ev in row["followups"]:
            option = ev["args"]["option"]
            assert ev["tool"] == "read_source" and option not in seen
            seen.add(option)
            spec = bound["arms"][arm][option]
            expected = orig.view(bound["document"], *spec["range"])
            packet = ev["packet"]
            assert all(packet[k] == v for k, v in expected.items())
            assert packet["tokens"] == spec["cost"] and packet["kind"] == spec["kind"]
            spent += packet["tokens"]
            assert packet["remaining"] == reader.CAP - spent >= 0
        visible(row, rows[q])


def run(workers, live):
    out = prepare.OUT
    frozen = study.read(out / "freeze.json")
    assert frozen["optionsSHA256"] == study.filehash(out / "option-bank.json")
    design, _ = study.verify_seal(out)
    assert design["instructions"] == prepare.INSTRUCTIONS
    with (
        study.context(out, out.name),
        patch.object(interactive, "TOOLS", prepare.HERE / "transport.py"),
        patch.object(interactive, "broker", bank),
        patch.object(interactive, "prompt", prepare.prompt),
    ):
        if live and not (out / "answers.json").exists():
            interactive.answers(out, True, workers)
        interactive.answers(out, False, workers)
        verify_choices()
        if live and not (out / "reviews.json").exists():
            study.grades(out, True, workers, visible_evidence=visible)
        study.grades(out, False, workers, visible_evidence=visible)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    cli.add_argument("--live", action="store_true")
    args = cli.parse_args()
    run(args.workers, args.live)
