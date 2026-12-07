"""Run an automatic-row transfer test using the primary trial's unchanged adaptive answer loop."""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from demo.table_citation_lab import trial as base  # noqa: E402
from fli_demo.auto_table_evidence_mcp import AutoTableEvidenceServer  # noqa: E402
from fli_demo.compact_table_citations_mcp import CompactRowServer  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = base.OUT / "autolink"
FIXTURE = HERE / "fixture"
SEED = 20261207


def checked_file(path, info):
    if path.exists():
        assert base.read(path) == json.loads(json.dumps(info)), "Sealed inputs changed: " + str(path)
    else:
        base.save(path, info)
    return base.sha(path.read_bytes())


def freeze():
    paths = [
        Path(__file__),
        HERE / "protocol.md",
        ROOT / "src/fli_demo/auto_table_evidence_mcp.py",
        ROOT / "tests/test_auto_table_evidence_mcp.py",
        base.OUT / "recovery/freeze.json",
        ROOT / "src/fli_demo/table_evidence_lookup_mcp.py",
        Path(base.__file__),
        Path(base.model.__file__),
        Path(base.model.prior.__file__),
        Path(base.model.qc.__file__),
    ]
    return checked_file(
        OUT / "method-freeze.json",
        {
            "files": {str(p.relative_to(ROOT)): base.sha(p.read_bytes()) for p in paths},
            "instructions": base.INSTRUCTIONS,
            "choices": base.CHOICE,
            "final": base.FINAL,
            "seed": SEED,
            "maxFollowups": base.MAX_FOLLOW,
            "quotaGuard": base.model.prior.USAGE_CEILING,
            "models": base.MODELS,
            "disabledFeatures": base.model.DISABLED,
            "options": base.model.OPTIONS,
        },
    )


def seal():
    method = freeze()
    files = sorted(p for p in FIXTURE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert list(FIXTURE.glob("*/gold.json")), "Independent question fixtures must be sealed first"
    return checked_file(
        OUT / "manifest.json",
        {"method": method, "fixture": {str(p.relative_to(FIXTURE)): base.sha(p.read_bytes()) for p in files}},
    )


def schedule(tier):
    cases = [
        {"family": p.parent.name, "id": q["id"], "question": q["question"]}
        for p in sorted(FIXTURE.glob("*/gold.json"))
        for q in base.read(p)
    ]
    assert cases and len({c["id"] for c in cases}) == len(cases)
    random.Random(SEED).shuffle(cases)
    arms = ("compact", "auto")
    jobs = [{**c, "arm": a} for i, c in enumerate(cases) for a in (arms if i % 2 == 0 else arms[::-1])]
    return jobs if tier == "luna" else jobs[::-1]


@contextmanager
def server_for(family, arm):
    reader = AutoTableEvidenceServer if arm == "auto" else CompactRowServer
    server = reader(FIXTURE / family / "originals", library_id="autolink-" + family)
    try:
        yield server
    finally:
        server.library.db.close()
        if server.grid:
            server.grid.db.close()


def run(tier, replay):
    seal()
    # Configure a private copy of the primary harness. It retains the primary prompt builder, turn/attempt
    # verifier, transport, quota guard, binder, storage and replay loop. Both arms render compact labels.
    spec = importlib.util.spec_from_file_location("autolink_primary_harness", base.__file__)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    harness.OUT, harness.WORK = OUT, base.WORK / "autolink"
    harness.seal, harness.schedule, harness.server_for = seal, schedule, server_for
    harness.public_packet = lambda server, arm, query: base.public_packet(server, "compact", query)
    harness.bind = lambda server, arm, answer, searches: base.bind(server, "compact", answer, searches)
    harness.run(tier, replay)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", choices=base.MODELS)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if args.tier:
        run(args.tier, args.verify)
    else:
        print(freeze())
