"""Wait for frozen native receipts, then complete the registered original-source checks offline."""

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for

from . import details, granularity, matched, prepare

if __name__ == "__main__":
    wait_for(prepare.OUT / "answers.json")
    matched.run()
    wait_for(prepare.OUT / "results-3-arms.json")
    details.run()
    wait_for(study.root_for("capability-menu-granularity") / "reviews.json")
    granularity.run()
