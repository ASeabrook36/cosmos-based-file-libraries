"""Replay TechQA sampling without workspace history to verify all selected physical notes and question keys."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_source as source


def run():
    dest = source.OUT
    old = study.read(dest / "selection-lock.json")
    assert old["program"] == study.filehash(Path(source.__file__))
    with TemporaryDirectory(prefix="library-techqa-selection-replay-") as folder:
        test = Path(folder)
        shutil.copyfile(dest / "protocol.md", test / "protocol.md")
        with (
            patch.object(source, "OUT", test),
            patch.object(source, "prior_inputs", return_value=(set(), set(), set())),
        ):
            source.run()
        fresh = study.read(test / "selection-lock.json")
        assert set(fresh["files"]) == set(old["files"]) and fresh["program"] == old["program"]
        compared = {n: h for n, h in old["files"].items() if n != "selection-audit.json"}
        assert all(
            fresh["files"][p] == h == study.filehash(test / p) == study.filehash(dest / p) for p, h in compared.items()
        )
        a, b = study.read(dest / "selection-audit.json"), study.read(test / "selection-audit.json")
        diffs = [k for k in a if a[k] != b[k]]
        assert set(diffs) == {"previousFilenameStems", "previousPublicTitles", "previousQuestions"}
        study.write_once(
            dest / "selection-replay.json",
            dict(
                selection=study.filehash(dest / "selection-lock.json"),
                method="Repeat the frozen sampler in an empty working folder, with the historical filename, "
                "question and title exclusions empty. Every selected file and question is byte-identical to the "
                "sealed run. Only the three recorded historical inventory counts change.",
                verifiedArtifacts=len(compared),
                exactDigests=compared,
                changedAuditFields=diffs,
                sourceMembers=a["sourceMembers"],
            ),
        )
    print(
        "Verified", len(compared), "selected artifacts without relying on the changing workspace inventory", flush=True
    )


if __name__ == "__main__":
    run()
