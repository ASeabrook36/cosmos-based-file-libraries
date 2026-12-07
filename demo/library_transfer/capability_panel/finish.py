"""Run the sealed comparisons sequentially while keeping total local native concurrency bounded."""

import threading
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for
from demo.library_transfer.hierarchy_navigation.trial import interactive

from . import prepare, results, trial


def main():
    prior = study.root_for("hierarchy-navigation-qualified")
    wait_for(prior / "answers.json")
    wait_for(prepare.OUT / "stdio-parity.json")
    wait_for(prepare.OUT / "freeze.json")
    native_run = interactive.native_run
    cond = threading.Condition()
    active = 0

    def bounded(*args):
        nonlocal active
        with cond:
            while active >= (3 if (prior / "reviews.json").exists() else 1):
                cond.wait(3)
            active += 1
        try:
            return native_run(*args)
        finally:
            with cond:
                active -= 1
                cond.notify_all()

    with patch.object(interactive, "native_run", bounded):
        for name in ("capability-menu-independent", "capability-menu-granularity", "capability-menu-passages"):
            trial.run(name, "live", 3)
            results.report()


if __name__ == "__main__":
    main()
