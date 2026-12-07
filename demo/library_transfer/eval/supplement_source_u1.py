"""Finish two original standalone blind reviews using their frozen instructions and shared included-quota leases."""

import sys
from unittest.mock import patch

from demo.library_transfer.reading_note import trial as notes

from . import study, supplement


def reading_notes(action):
    argv = ["reading_note", action, "--panel", "u1", "--workers", "2"]
    with patch.object(sys, "argv", argv):
        notes.main()


def main():
    prerequisite = study.root_for("menu-core-u1") / "reviews.json"
    if not prerequisite.exists():
        raise RuntimeError("The ranked U1 independent reviews have priority and must complete first")
    for stage in ("reading-note-u1", "u1-bundle"):
        out = study.root_for(stage)
        d, _ = study.verify_seal(out)
        assert d["instructions"] == study.native.INSTRUCTION and d["grading"] == study.RULES
        assert d["quotaGuardPercent"] == 90 and (out / "answers.json").is_file()
        with study.context(out, stage), supplement.metered(out, out / "freeze.json", 90):
            if stage == "reading-note-u1":
                reading_notes("verify-answers")
                if not (out / "reviews.json").is_file():
                    reading_notes("grade")
                reading_notes("verify-grades")
            else:
                study.answers(out, stage, False, 2)
                if not (out / "reviews.json").is_file():
                    study.grades(out, True, 2)
                study.grades(out, False, 2)


if __name__ == "__main__":
    main()
