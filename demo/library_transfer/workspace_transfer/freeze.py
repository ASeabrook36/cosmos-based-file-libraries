"""Commit the policies, models and original workspaces before publishing the held-out transfer questions."""

import argparse
import hashlib
import time
from pathlib import Path

from demo.library_transfer.eval import study

from .build import CACHE, INPUTS, OUT, PANELS
from .local_weights import ARTIFACTS
from .local_weights import ROOT as WEIGHTS

HERE = Path(__file__).resolve().parent
POLICIES = (
    "protocol.md",
    "operations.py",
    "reader.py",
    "actions.py",
    "actions_protocol.md",
    "interactive.py",
    "offline.py",
    "offline_protocol.md",
    "offline_study.py",
    "build.py",
    "pages.py",
    "local_ocr.cjs",
    "local_weights.py",
    "freeze.py",
)
PARENTS = (
    "workspace_build/reader.py",
    "workspace_build/scoped.py",
    "workspace_build/fast_packet.py",
    "workspace_build/intake.py",
    "workspace_build/index.py",
    "workspace_build/intake_audit.py",
    "reader/engine.py",
    "reader/dense.py",
    "reader/encoder_worker.py",
    "claim_evidence/reader.py",
    "paper_tree/nodes.py",
    "mixed_operations/reader.py",
    "verified_table_ops/operation.py",
    "verified_table_ops/plan.py",
)


def policy():
    files = [HERE / n for n in POLICIES] + [HERE.parent / n for n in PARENTS]
    return dict(
        files={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files},
        sourceReservation=study.filehash(INPUTS / "reservation.json"),
        strictCohort=study.filehash(INPUTS / "strict-cohort.json"),
        modelArtifacts={name: {"bytes": size, "sha256": value} for name, (_, size, value) in ARTIFACTS.items()},
    )


def snapshot():
    sealed = study.read(OUT / "policy-lock.json")
    if sealed != policy():
        raise ValueError("Prospectively committed search or answer policy changed")
    result = dict(policy=study.filehash(OUT / "policy-lock.json"), panels={})
    for panel in PANELS:
        directory = CACHE / "local-index-v1" / panel
        base = OUT / panel
        audited = study.read(base / "verified-index.json")
        src = study.read(base / "intake/complete.json")
        idx = study.read(base / "index-lock.json")
        assert idx["sourceIntake"] == study.filehash(base / "intake/complete.json")
        assert idx["rawManifest"] == study.filehash(INPUTS / (panel + ".json"))
        assert len(src["files"]) == idx["counts"]["documents"]
        assert audited["indexLock"] == study.filehash(base / "index-lock.json")
        for row in src["files"]:
            assert study.filehash(CACHE / "input" / panel / row["path"]) == row["revision"]
            assert study.filehash(base / "intake" / row["filename"]) == row["gzipSHA256"]
        for name, value in idx["files"].items():
            assert Path(name).name == name and study.filehash(directory / name) == value
        result["panels"][panel] = dict(
            index=audited["indexLock"],
            verifiedIndex=study.filehash(base / "verified-index.json"),
            sourceAudit=study.filehash(base / "intake-audit.json"),
            intake=idx["sourceIntake"],
        )
    return result


def verify():
    saved = study.read(OUT / "freeze.json")
    if saved != snapshot():
        raise ValueError("Source or policy hash differs from the hidden-question release")
    return saved


def run(only_policy=False, wait=False):
    study.write_once(OUT / "policy-lock.json", policy())
    if only_policy:
        return
    if wait:
        while not all((OUT / p / "verified-index.json").is_file() for p in PANELS):
            time.sleep(10)
    for name, (_, size, expected) in ARTIFACTS.items():
        p = WEIGHTS / name
        assert p.stat().st_size == size
        with p.open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == expected
    study.write_once(OUT / "freeze.json", snapshot())
    print("Transfer freeze verified", verify()["panels"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--policy-only", action="store_true")
    cli.add_argument("--wait", action="store_true")
    args = cli.parse_args()
    run(args.policy_only, args.wait)
