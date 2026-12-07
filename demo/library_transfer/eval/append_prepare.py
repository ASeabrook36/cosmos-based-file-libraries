"""Seal exact seed and augmented source pairs and verify the complete source coverage before native sessions."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from demo.library_transfer.reinvest.engine import locator

from . import study
from .compact_outcomes import validate_labels

PANELS = ("unscoped", "external-c-scoped")
PARENT = {"unscoped": "raw-unscoped", "external-c-scoped": "external-c-scoped"}
ARMS = ["structure", "structure_append", "raw_multiscale", "raw_multiscale_append"]


def prepare(panel):
    parent = PARENT[panel]
    dp, pqs = study.verify_seal(study.root_for(parent))
    fixture = study.ROOT / dp["fixture"]
    stage = "append-" + panel
    out = study.root_for(stage)
    files = sorted(p for p in (study.TRIAL / "reinvest").iterdir() if p.is_file())
    h = hashlib.sha256()
    for p in files:
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    assert h.hexdigest() == "221551b1d73cef43730ab6bfff7ed04c50b4831d06839b66825220f5f7b9eb02"
    seal = files + [
        study.HERE / (z + ext)
        for z, ext in (("append-protocol", ".md"), ("append_prepare", ".py"), ("append_study", ".py"))
    ]
    seal += list((study.TRIAL / "raw_controls").glob("*.py")) + [
        study.TRIAL / "allocator/engine.py",
        study.TRIAL / "scoped/reader.py",
    ]
    path = out / "reader-packets.json"
    args = argparse.Namespace(
        stage=stage, cap=900, arms=ARMS, seal_file=seal, reuse_baselines=parent, packets_file=path
    )
    study.design(args, out, fixture)
    scope = "confirmed" if panel == "external-c-scoped" else "library"
    cmd = [
        sys.executable,
        "-m",
        "demo.library_transfer.reinvest",
        "--fixture",
        str(fixture),
        "--questions",
        str(out / "questions.json"),
        "--output",
        str(path),
        "--scope",
        scope,
        "--cache",
        "/private/tmp/fli-raw-confirmation.sqlite",
        "--audit",
        str(out / "row-and-rank-audit.json"),
    ]
    if not path.exists():
        subprocess.run(cmd, cwd=study.ROOT, check=True)
    raw = {}
    if "raw_multiscale" not in dp["arms"]:
        other = Path("/private/tmp/fli-source-append-c-raw-check.json")
        # Rebuild the native source seed independently through the frozen raw controls' own public entry point.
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
                str(other),
                "--scope",
                scope,
                "--cache",
                "/private/tmp/fli-raw-confirmation.sqlite",
            ],
            cwd=study.ROOT,
            check=True,
        )
        raw = {q["id"]: q["arms"]["raw_multiscale"] for q in study.read(other)}
    known = {f.relative_to(fixture / "corpus").as_posix() for f in (fixture / "corpus").rglob("*") if f.is_file()}
    pairs = []
    for q in study.read(path):
        qid = q["id"]
        for seed in ("structure", "raw_multiscale"):
            base, added = q["arms"][seed], q["arms"][seed + "_append"]
            original = raw[qid] if raw and seed == "raw_multiscale" else pqs[qid][seed]
            assert (
                base["text"] == original["text"]
                and base["sources"] == original["sources"]
                and base["tokens"] == original["tokens"]
            )
            old = {locator(r) for r in base["sources"]}
            new = {locator(r) for r in added["sources"]}
            assert old <= new and (old != new or added["text"] == base["text"])
            assert len(new - old) == added["addedSourceSlices"]
            validate_labels(added, known)
            doc = base["resolvedDocument"]
            assert (doc is not None) == (panel == "external-c-scoped")
            assert doc is None or all(s["document"] == doc for s in added["sources"])
            pairs.append(
                dict(
                    id=qid,
                    seed=seed,
                    seedSlices=len(old),
                    additionalSlices=len(new - old),
                    finalTokens=added["tokens"],
                    identicalText=base["text"] == added["text"],
                    resolvedDocument=doc,
                )
            )
    study.write_once(out / "seed-preservation.json", pairs)
    study.freeze(args, out, fixture)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    prepare(p.parse_args().panel)
