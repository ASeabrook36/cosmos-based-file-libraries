"""Replay every completed selector or answer in a drained secondary study, including its raw native event stream."""

import argparse
from collections import Counter

from demo.library_transfer.evidence_menu import selector
from demo.library_transfer.evidence_menu.service import dispatch

from . import study
from .drain_secondary import TARGETS


def replay(stage):
    out = study.root_for(stage)
    is_menu = stage.startswith("menu-")
    menus = source = None
    qs = {}
    if is_menu:
        _, design, menus = selector.seal(stage.removeprefix("menu-"))
        source = study.ROOT / design["fixture"] / "corpus"
    if (out / "freeze.json").exists():
        d, qs = study.verify_seal(out)
    tags = []
    with study.context(out, stage):
        physical = study.native.WORK / "sessions"
        for p in sorted((out / "sessions").rglob("receipt.json")):
            tag = p.parent.relative_to(out / "sessions")
            parts = tag.parts
            if parts[0] == "select":
                q, kind = parts[1].rsplit("-", 1)
                m = menus[q]
                data = study.native.session(str(tag), selector.prompt(m, kind), selector.SCHEMA, selector.MODEL, False)
                original = dispatch(m, data["decision"]["choices"], source)
                saved = study.read(out / "selections" / (parts[1] + ".json"))
                assert original == saved["view"] and data["thread"] == saved["thread"]
            else:
                assert parts[0] == "answer" and len(parts) == 3
                tier, last = parts[1:]
                candidates = [a for a in d["arms"] if last.endswith("-" + a)]
                assert len(candidates) == 1
                arm = candidates[0]
                q = last.removesuffix("-" + arm)
                raw = study.native.prompt(qs[q]["question"], qs[q][arm]["text"])
                data = study.native.session(str(tag), raw, study.native.live.FINAL, study.native.MODELS[tier], False)
            assert study.read(physical / tag / "receipt.json") == data
            tags.append({"receipt": str(tag), "thread": data["thread"], "sha256": study.filehash(p)})
        private = {str(p.parent.relative_to(physical)) for p in physical.rglob("receipt.json")}
        assert private == {r["receipt"] for r in tags}
        open_turns = []
        for p in physical.rglob("events-*.jsonl"):
            if not (p.parent / "receipt.json").exists():
                completed = [e for e in study.native.live.events(p) if e["type"] == "turn.completed"]
                if completed:
                    open_turns.append(str(p.parent.relative_to(physical)))
        assert not open_turns, open_turns
    trial = {
        "stage": stage,
        "note": "Drained at the question-group boundary. Every archived and private completed native "
        "event stream matches its regenerated prompt, schema, model, decision and provider usage. This is a partial "
        "operational audit, with no early answer grading or accuracy estimates.",
        "counts": dict(Counter(r["receipt"].split("/")[0] for r in tags)),
        "unarchivedCompletedTurns": open_turns,
        "receipts": tags,
    }
    study.write_once(out / "drained-receipts-20261206.json", trial)
    print(stage, trial["counts"], "all validated", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=sorted(TARGETS))
    replay(p.parse_args().stage)
