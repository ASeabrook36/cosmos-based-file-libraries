"""Replay one older selection whose saved question trimmed the release's trailing space."""

from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import history


def run():
    root, rows = history.materials("first85")
    pub = {s: history.prepare.read(s) for s in ("train", "dev")}
    corrected = []
    changed = []
    for q in rows:
        original = next(x["question"] for x in pub[q["split"]][q["paper"]]["qas"] if x["question_id"] == q["id"])
        assert original.strip() == q["question"].strip()
        corrected.append({**q, "question": original})
        if original != q["question"]:
            changed.append(q["id"])
    assert len(changed) == 1
    study.write_once(
        history.OLDER / "first85" / "original-question-whitespace.json",
        dict(
            affected=changed,
            method=study.filehash(Path(__file__)),
            handling="Use verbatim original publisher question, "
            "restoring its single trailing space. All source identities, methods and labels are preserved.",
        ),
    )
    with patch.object(history, "materials", return_value=(root, corrected)):
        history.run("first85")


if __name__ == "__main__":
    run()
