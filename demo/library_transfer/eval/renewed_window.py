"""Resume sealed experiments after an operator reset of the included Codex allowance."""

import argparse
import os
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from . import study, supplement


@contextmanager
def bulk_window(out, freeze, cap):
    window = study.qc.rate_limits()["primary"]["resetsAt"]
    appendix = out / "included-renewal" / str(window)
    study.write_once(appendix / "protocol.json", {
        "priorFreeze": study.filehash(freeze),
        "windowEnds": window,
        "originalBulkCeiling": cap,
        "implementation": study.filehash(Path(__file__)),
        "admission": "Original live per-attempt included Codex meter, with a separate renewed-window receipt.",
    })
    original = study.native.live.meter

    def meter(work):
        reading = original(work)
        if reading["primary"]["resetsAt"] != window:
            raise RuntimeError("Included window changed during this phase")
        study.qc.save(appendix / "meter" / f"{time.time_ns()}-{os.getpid()}.json", reading)
        return reading

    with patch.object(study.native.live, "meter", meter):
        yield


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=sorted(supplement.STAGES))
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    args = cli.parse_args()
    with patch.object(supplement, "metered", bulk_window):
        supplement.run(args.stage, args.workers)
