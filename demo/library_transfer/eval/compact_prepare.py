"""Seal both frozen-allocator panels and their per-question matched controls without reading other panels."""

import argparse
import hashlib
import subprocess
import sys

from . import study


def prepare(parent, short_name):
    source = study.root_for(parent)
    base_design, base = study.verify_seal(source)
    fixture = study.ROOT / base_design["fixture"]
    family = "compact-" + short_name
    out = study.root_for(family)
    matched = study.root_for(family + "-matched")
    files = [f for f in (study.TRIAL / "allocator").iterdir() if f.is_file()]
    digest = hashlib.sha256()
    for f in sorted(files):
        digest.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    assert digest.hexdigest() == "6e979dddf9171ac3267fb06a342b4dc2047dcaf7686c9481e7546617021f010a"
    files.extend([study.HERE / "compact-protocol.md", study.HERE / "compact_prepare.py"])
    variants = [
        (out, parent, ["flat", "nearby", "structure", "compact"]),
        (matched, family, ["compact", "flat_matched", "nearby_matched", "structure_matched"]),
    ]
    for dest, trial, arms in variants:
        args = argparse.Namespace(stage=dest.name, cap=900, arms=arms, seal_file=files, reuse_baselines=trial)
        study.design(args, dest, fixture)
    candidate = out / "compact-reader-packets.json"
    if not candidate.exists():
        subprocess.run(
            [
                sys.executable,
                "-m",
                "demo.library_transfer.allocator",
                "--corpus",
                str(fixture / "corpus"),
                "--questions",
                str(out / "questions.json"),
                "--output",
                str(candidate),
                "--matched-controls",
                "--cache",
                "/private/tmp/fli-ingest-confirmation-vecs.sqlite",
            ],
            cwd=study.ROOT,
            check=True,
        )
    data = study.read(candidate)
    main_raw = out / "reader-packets.json"
    if not main_raw.exists():
        combined = []
        for row in data:
            q = base[row["id"]]
            combined.append(
                dict(
                    id=row["id"],
                    question=row["question"],
                    arms={**{a: q[a] for a in ("flat", "nearby", "structure")}, "compact": row["arms"]["compact"]},
                )
            )
        study.write_once(main_raw, combined)
    for dest, trial, arms in variants:
        path = main_raw if dest == out else candidate
        args = argparse.Namespace(
            stage=dest.name, cap=900, arms=arms, seal_file=files, reuse_baselines=trial, packets_file=path
        )
        study.freeze(args, dest, fixture)
    for row in data:
        cap = max(48, row["arms"]["compact"]["tokens"])
        assert all(row["arms"][a + "_matched"]["tokens"] <= cap for a in ("flat", "nearby", "structure"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("primary", "external-a"))
    item = parser.parse_args().panel
    prepare(item, item)
