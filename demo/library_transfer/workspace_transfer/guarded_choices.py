"""Compare per-hit action constraints with the identical frozen on-device prompts."""

import argparse
import fcntl
import json
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import interactive, interactive_grade, offline
from .build import OUT

ROOT = study.RECORDS / "workspace-chooser-bound"
BASE = interactive.RESULT
REQUEST = interactive.request
HERE = Path(__file__).resolve().parent


def bind(schema, offers):
    """Restrict the decoder to the displayed (action, hit) pairs, including finish on hit zero."""
    allowed = {"finish": [0]}
    for offer in offers:
        for action in offer["actions"]:
            allowed.setdefault(action, []).append(offer["hit"])
    permitted = schema["properties"]["action"]["enum"]
    if any(action not in permitted for action in allowed):
        raise ValueError("A displayed action has no reader implementation")
    branches = []
    for action in permitted:
        if action not in allowed:
            continue
        props = {
            **schema["properties"],
            "action": {"type": "string", "const": action},
            "hit": {"type": "integer", "enum": allowed[action]},
        }
        branches.append({**schema, "properties": props})
    return {"oneOf": branches}


def request(model, root, system, prompt, schema, limit):
    if "action" in schema["properties"]:
        offers = json.loads(prompt.rsplit("\n\nAvailable reads\n", 1)[1])
        schema = bind(schema, offers)
    return REQUEST(model, root, system, prompt, schema, limit)


def reserve():
    inputs = ("actions.py", "actions_protocol.md", "interactive.py", "offline.py", "guarded_choices.py")
    study.write_once(
        ROOT / "reservation.json",
        dict(
            files={n: study.filehash(HERE / n) for n in inputs},
            policy=study.filehash(OUT / "policy-lock.json"),
            question="Does allowing only the printed hit/action pairs improve supported answers and valid actions?",
            sample="Every original chooser question, 12 historical, 45 prospectively selected, same two local models.",
            intervention="The decoder permits only labeled action/hit pairs. Prompt bytes, other schema fields, "
            "source hits, budgets, executable actions, scoring and number of calls match the original menu.",
            outcomes="Fully supported answers, invalid choices, positive and negative changes, observed time and model "
            "tokens. Report both menus and both tiers. A valid choice can still return an unhelpful source.",
            reason="Historical small-model choices motivated this secondary. Fresh scores are separate from pilot.",
        ),
    )


def run(stage):
    reserve()
    dest = ROOT / stage
    dest.mkdir(exist_ok=True)
    with (dest / "driver.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while not (BASE / stage / "readout.md").is_file():
            time.sleep(20)
        with ExitStack() as stack:
            lane = stack.enter_context((offline.OUT / "hardware-lane.lock").open("a+"))
            fcntl.flock(lane, fcntl.LOCK_EX)
            stack.enter_context(patch.object(interactive, "RESULT", ROOT))
            stack.enter_context(patch.object(interactive_grade, "RESULT", ROOT))
            stack.enter_context(patch.object(interactive, "request", request))
            for tier in offline.MODELS:
                if not (dest / (tier + "-complete.json")).exists():
                    interactive.run(stage, tier)
            interactive_grade.score(stage)
        from .choice_effect import run as compare

        compare(stage)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["reserve", "pilot", "strict", "finish"])
    args = cli.parse_args()
    if args.action == "reserve":
        reserve()
    elif args.action == "finish":
        for part in ("pilot", "strict"):
            run(part)
    else:
        run(args.action)
