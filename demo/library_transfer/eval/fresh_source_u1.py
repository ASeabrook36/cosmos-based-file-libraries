"""Resume the two first-panel studies using the unchanged bulk guard in an independently verified fresh window."""

import sys
from unittest.mock import patch

from demo.library_transfer.reading_note import trial

from . import first_panel_source_results, study

WINDOW = 1797209647


def finish(stage, workers):
    out = study.root_for(stage)
    d, _ = study.verify_seal(out)
    assert d["quotaGuardPercent"] == study.native.live.USAGE_CEILING == 90
    assert d["instructions"] == study.native.INSTRUCTION and d["grading"] == study.RULES
    assert (study.root_for("menu-core-u1") / "reviews.json").is_file()
    phase = out / "included-window-1797209647"
    study.write_once(
        phase / "protocol.json",
        {
            "frozenStudy": study.filehash(out / "freeze.json"),
            "verifiedWindowResetsAt": WINDOW,
            "guard": 90,
            "workers": workers,
            "scope": "Resume the original frozen study under its original included-quota meter "
            "after the account window changed. A different deadline pauses admission. "
            "All completed original and supplemental receipts remain reusable.",
        },
    )
    original_meter = study.native.live.meter

    def meter(_):
        reading = original_meter(phase)
        if reading["primary"]["resetsAt"] != WINDOW:
            raise RuntimeError("Fresh included-quota window identity changed before dispatch")
        return reading

    with study.context(out, stage), patch.object(study.native.live, "meter", meter):
        if stage == "reading-note-u1":
            for action in ("verify-answers", "grade", "verify-grades"):
                if action == "grade" and (out / "reviews.json").exists():
                    continue
                with patch.object(sys, "argv", ["notes", action, "--panel", "u1", "--workers", str(workers)]):
                    trial.main()
        elif stage in ("u1-bundle", "u2-bundle"):
            if not (out / "answers.json").exists():
                study.answers(out, stage, True, workers)
            study.answers(out, stage, False, workers)
            if not (out / "reviews.json").exists():
                study.grades(out, True, workers)
            study.grades(out, False, workers)
        else:
            raise ValueError("Unknown frozen source study")


if __name__ == "__main__":
    for label in ("reading-note-u1", "u1-bundle"):
        finish(label, 3)
        first_panel_source_results.report(label)
