"""Enforce the tighter worksheet panel limit on every physical Codex model invocation, including retries."""

import os
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace


def require_room(options, force=False):
    from quota_cli import load
    from run_source_context import ContextPilot

    ContextPilot.guard(options, force)
    meter = load(options.quota_state / "state.json")["meter"]
    windows = [x for x in (meter.get("primary"), meter.get("secondary")) if x]
    if not windows or meter.get("spendControlReached") or max(w["usedPercent"] for w in windows) >= 70:
        raise RuntimeError("Local worksheet study reached its 70% included allowance ceiling")


if __name__ == "__main__":
    if "exec" in sys.argv[1:]:
        args = SimpleNamespace(
            quota_state=Path(os.environ["FLI_CELL_METER"]),
            work=Path(os.environ["FLI_CELL_WORK"]),
            until=datetime.fromisoformat(os.environ["FLI_CELL_UNTIL"]),
        )
        try:
            require_room(args)
        except RuntimeError as failure:
            print(str(failure), file=sys.stderr)
            sys.exit(75)
    binary = os.environ["FLI_CELL_CODEX"]
    os.execv(binary, [binary, *sys.argv[1:]])
