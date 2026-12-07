"""Seal raw passage competitors with the exact same corpus scope as each existing structural comparator."""

import argparse
import hashlib
import subprocess
import sys

from demo.library_transfer.raw_controls import ARMS

from . import study

PANELS = ("primary", "unscoped", "external-b-scoped")


def prepare(panel):
    parent = study.root_for(panel)
    design, baseline = study.verify_seal(parent)
    fixture = study.ROOT / design["fixture"]
    stage = "raw-" + panel
    out = study.root_for(stage)
    hashed = sorted(f for f in (study.TRIAL / "raw_controls").iterdir() if f.is_file())
    h = hashlib.sha256()
    for f in hashed:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    assert h.hexdigest() == "4404dccd0904e014b2f007b236009465abc8322677da4791dd27db4438da585e"
    seal_files = hashed + [
        study.HERE / "raw-protocol.md",
        study.HERE / "raw_prepare.py",
        study.TRIAL / "scoped/reader.py",
        study.HERE / "confirmed_packets.py",
    ]
    raw = out / "reader-packets.json"
    args = argparse.Namespace(
        stage=stage, cap=900, arms=["structure", *ARMS], seal_file=seal_files, reuse_baselines=panel, packets_file=raw
    )
    study.design(args, out, fixture)
    if not raw.exists():
        scope = "confirmed" if panel == "external-b-scoped" else "library"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "demo.library_transfer.raw_controls",
                "--fixture",
                str(fixture),
                "--questions",
                str(out / "questions.json"),
                "--output",
                str(raw),
                "--scope",
                scope,
                "--cache",
                "/private/tmp/fli-raw-confirmation.sqlite",
            ],
            cwd=study.ROOT,
            check=True,
        )
    observations = []
    for q in study.read(raw):
        orig = baseline[q["id"]]["structure"]
        got = q["arms"]["structure"]
        assert orig["text"] == got["text"] and orig["sources"] == got["sources"] and orig["tokens"] == got["tokens"], q[
            "id"
        ]
        doc = got["resolvedDocument"]
        if panel == "external-b-scoped":
            assert doc and got["searchQuery"] != q["question"]
            assert all(s["document"] == doc for v in q["arms"].values() for s in v["sources"])
        else:
            assert doc is None and got["searchQuery"] == q["question"]
        observations.append(
            dict(
                id=q["id"],
                fileScope=doc,
                sourceAnchorsVerified=True,
                structuralPacketSHA256=study.qc.digest(orig["text"].encode()),
            )
        )
    study.write_once(out / "scope-verification.json", observations)
    study.freeze(args, out, fixture)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    prepare(p.parse_args().panel)
