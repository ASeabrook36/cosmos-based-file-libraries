"""Run genuine MCP tool choices and replay every returned source, success and failed attempt."""

import argparse
from contextlib import contextmanager
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy_navigation.trial import interactive

from . import prepare


@contextmanager
def frozen_bank(_design, live):
    yield prepare.OUT / "bank.json" if live else None


def visible(answer, q):
    arm = answer["arm"]
    assert study.qc.digest(prepare.prompt(q, arm).encode()) == answer["promptSHA256"]
    return "\n\n".join([q[arm]["text"], *[row["packet"]["text"] for row in answer["followups"]]])


def verify(out):
    import json

    _, questions = study.verify_seal(out)
    actions = study.read(prepare.OUT / "bank.json")["queries"]
    for a in study.read(out / "answers.json"):
        q = a["id"]
        binding = actions[q]
        spent = binding["openingTokens"]
        visible(a, questions[q])
        seen = set()
        for e in a["followups"]:
            assert e["tool"] == "read_source"
            hit, kind = e["args"]["hit"], e["args"]["kind"]
            expected = binding["hits"][hit][kind]["packet"]
            assert e["packet"] == {**expected, "hit": hit, "kind": kind}
            assert (hit, kind) not in seen
            seen.add((hit, kind))
            spent += expected["tokens"]
        path = out / "sessions" / a["receipt"]
        final = len(study.read(path / "receipt.json")["attempts"])
        note = path / f"source-{final}.attempts.jsonl"
        attempts = [json.loads(x) for x in note.read_text().splitlines()] if note.exists() else []
        # The CLI can reject a malformed tool call before it reaches the server.
        assert len(attempts) <= a["attemptedCalls"]
        assert a["followupCalls"] == len(seen) <= min(2, len(attempts)) and spent <= 1200
        for e in a["followups"]:
            assert e["args"] in attempts[:2]


def run(stage, action, workers):
    out = study.root_for(stage)
    live = action == "live"
    with study.context(out, stage):
        if stage.endswith("passages"):
            if live and not (out / "answers.json").exists():
                study.answers(out, stage, True, workers)
            study.answers(out, stage, False, workers)
            if live and not (out / "reviews.json").exists():
                study.grades(out, True, workers)
            study.grades(out, False, workers)
            return
        with (
            patch.object(interactive, "TOOLS", prepare.HERE / "service.py"),
            patch.object(interactive, "prompt", prepare.prompt),
            patch.object(interactive, "broker", frozen_bank),
        ):
            if live and not (out / "answers.json").exists():
                interactive.answers(out, True, workers)
            interactive.answers(out, False, workers)
            verify(out)
            if live and not (out / "reviews.json").exists():
                study.grades(out, True, workers, visible_evidence=visible)
            study.grades(out, False, workers, visible_evidence=visible)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "stage", choices=("capability-menu-independent", "capability-menu-granularity", "capability-menu-passages")
    )
    p.add_argument("action", choices=("live", "verify"))
    p.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    a = p.parse_args()
    run(a.stage, a.action, a.workers)
