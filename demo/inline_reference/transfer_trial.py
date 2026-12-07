"""Run the identical serial experiment against the independent two-step reference library."""

import importlib.util
from pathlib import Path

from demo.inline_reference import run_trial as matched

WORK = Path("/private/tmp/fli-inline-reference-transfer-20261204")
FIXTURE = matched.HERE / "transfer"
RECORD = matched.ROOT / "records/local-inline-reference-transfer-trials-20261204.json"
ARCHIVE = matched.ROOT / "output/inline-reference-transfer-replay.zip"


def configured_runner():
    # Keep the primary experiment importable and replayable in the same interpreter.
    # The fresh module shares the exact orchestration and source-validation code.
    spec = importlib.util.spec_from_file_location("inline_transfer_driver", matched.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.WORK, module.FIXTURE, module.RECORD, module.ARCHIVE = WORK, FIXTURE, RECORD, ARCHIVE
    base_freeze = module.freeze

    def freeze(work=None):
        seal = base_freeze()
        additional = [Path(__file__), matched.HERE / "transfer_protocol.md", matched.HERE / "assess.py"]
        for path in additional:
            seal["files"][str(path.relative_to(matched.ROOT))] = matched.qc.digest(path.read_bytes())
        if work is not None:
            path = work / "freeze.json"
            if path.is_file():
                assert seal == matched.qc.load(path), "Transfer inputs changed since freeze"
            else:
                matched.qc.save(path, seal)
        return seal

    module.freeze = freeze
    return module


if __name__ == "__main__":
    configured_runner().main()
