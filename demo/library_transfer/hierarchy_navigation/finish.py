"""Queue the three native reader workers behind the first independent bundle replication."""

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for

from . import qualified_trial


if __name__ == "__main__":
    wait_for(study.root_for("u2-bundle") / "reviews.json")
    qualified_trial.main("live", 3)
    wait_for(study.root_for("hierarchy-navigation-layout-audit") / "decisions.json")
    qualified_trial.main("report", 3)
