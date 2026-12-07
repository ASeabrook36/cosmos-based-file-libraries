"""Apply the sealed first experiment's model, budget and voting procedure on an independent second holdout."""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch

import grade_models
import run_models as run

ROOT = run.ROOT
HERE = run.HERE
FIXTURE = HERE / "holdout_v2"
OUT = ROOT / "records/governing-passage-trial-20261206/transfer-v2"
WORK = Path("/private/tmp/fli-governing-passages-v2-20261206")


def files():
    # Keep the original method and inherited reader locked alongside the independent inputs and new resolver.
    sources = [HERE / name for name in ("run_v2.py", "run_models.py", "grade_models.py", "protocol.md")]
    sources += [Path(run.qc.__file__), Path(run.live.__file__), Path(grade_models.common.__file__)]
    sources += sorted((ROOT / "src/fli_demo").glob("*.py"))
    sources += sorted((ROOT / "src/fli").glob("*.py"))
    from demo.governing_passage_trial import reader_v2

    source = Path(reader_v2.__file__)
    sources.extend(source.parent.rglob("*.py") if source.name == "__init__.py" else [source])
    sources.extend(
        p for p in FIXTURE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"
    )
    sources.append(HERE / "protocol_v2.md")
    return {str(p.relative_to(ROOT)): run.qc.digest(p.read_bytes()) for p in sorted(set(sources))}


def main(action, workers):
    from demo.governing_passage_trial import reader_v2

    # v1 is intentionally frozen. Supply the replacement reader only inside the v2 harness.
    with (
        patch.multiple(run, FIXTURE=FIXTURE, OUT=OUT, WORK=WORK, snapshot=files),
        patch.dict(sys.modules, {"fli_demo.governing_passages": reader_v2}),
    ):
        if action == "freeze":
            run.freeze()
        elif action in {"answer", "verify-answers"}:
            run.answers(action == "answer", workers)
        else:
            grade_models.grade(action == "grade", workers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "answer", "verify-answers", "grade", "verify-grades"))
    cli.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    opts = cli.parse_args()
    main(opts.action, opts.workers)
