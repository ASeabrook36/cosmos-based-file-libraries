"""Gate every physical benchmark model launch, including transport retries, on included Codex room."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace


def main():
    if "exec" in sys.argv[1:]:
        from run_source_context import ContextPilot

        work = Path(os.environ["FLI_TRANSFER_WORK"])
        try:
            ContextPilot.guard(SimpleNamespace(work=work, quota_state=work / "quota", until=None))
        except Exception as err:
            print(f"Cannot start included-quota call: {err}", file=sys.stderr)
            return 75
    binary = os.environ["FLI_TRANSFER_CODEX"]
    os.execv(binary, [binary, *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
