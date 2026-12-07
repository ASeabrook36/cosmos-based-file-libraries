"""Replay frozen inputs and archive this custom study's physical meter under its own receipt schema."""

import argparse
import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import report

from . import grade, run

OUT = run.OUT


def verified():
    design = study.read(OUT / "design.json")
    archived = OUT / "captured-original-grading.py"
    for name, h in design["inputs"].items():
        p = study.ROOT / name
        if name.endswith("/native_table_ops/grading.py"):
            assert study.filehash(archived) == h
            # The primary collaborator changed only its post-grading meter archive while this supplement ran.
            replaced = p.read_bytes().replace(
                b"        from .meter import capture\n        capture()",
                b'        subprocess.run([sys.executable,str(study.HERE/"meters.py"),'
                b'"--stage",root.name],cwd=study.ROOT,check=True)',
            )
            assert study.qc.digest(replaced) == h or study.filehash(p) == h
        else:
            assert study.filehash(p) == h, name
    f = study.read(OUT / "freeze.json")
    assert f["inputs"] == study.filehash(OUT / "design.json")
    for uid, h in f["sources"].items():
        assert study.filehash(OUT / "openings" / (uid + ".json.gz")) == h
    spec = importlib.util.spec_from_file_location("demo.library_transfer.native_table_ops._frozen_5k_rubric", archived)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.RULE == grade.grading.RULE and mod.ROLES == grade.grading.ROLES and mod.BATCH == grade.grading.BATCH
    return mod


def meter(cmd, *, cwd, check):
    assert (
        cmd == [sys.executable, str(study.HERE / "meters.py"), "--stage", OUT.name]
        and cwd == study.ROOT
        and check is True
    )
    assert study.read(OUT / "grades.json")["support"] == study.filehash(OUT / "support-plan.json")
    guards = []
    for p in sorted((study.native.WORK / "meter").glob("*.json")):
        d = study.read(p)
        vals = [w["usedPercent"] for w in (d["primary"], d["secondary"]) if w]
        assert d["limitId"] == "codex" and d["spendControlReached"] is False and vals and max(vals) < 90
        guards.append(dict(timeNs=int(p.stem), sha256=study.filehash(p), **d))
    excluded = report.archived(OUT)
    accepted = sum(len(study.read(p)["attempts"]) for p in (OUT / "sessions").rglob("receipt.json"))
    failed = sum(v.get("attempts", 0) for v in excluded.values())
    assert len(guards) >= accepted + failed
    study.write_once(
        OUT / "quota-guard.json",
        dict(
            cap=90,
            acceptedAttempts=accepted,
            excludedAttempts=failed,
            observations=guards,
            answers=study.filehash(OUT / "answers.json"),
            grades=study.filehash(OUT / "grades.json"),
        ),
    )


def main(stage):
    mod = verified()
    study.write_once(
        OUT / "meter-adapter.json",
        dict(
            rubric=study.filehash(OUT / "captured-original-grading.py"),
            originalFreeze=study.filehash(OUT / "freeze.json"),
            changedModule="primary stage's final bookkeeping call only",
            scope=(
                "Frozen answer and grade methods are unaltered. Verify this stage's actual custom schema "
                "and accepted/excluded provider receipts."
            ),
            implementation=study.filehash(Path(__file__)),
        ),
    )
    if stage == "answer":
        with patch.object(run, "freeze", verified):
            run.live()
        return
    if stage == "queue":
        while not (OUT / "answers.json").exists():
            time.sleep(5)
    assert (OUT / "answers.json").is_file()
    # Only the locally imported subprocess name in the grading module is replaced. It has one use,
    # after every independent vote and the immutable grade file have already been written.
    with patch.object(grade, "grading", mod), patch.object(grade, "subprocess", SimpleNamespace(run=meter)):
        grade.run()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("answer", "grade", "queue"))
    main(cli.parse_args().stage)
