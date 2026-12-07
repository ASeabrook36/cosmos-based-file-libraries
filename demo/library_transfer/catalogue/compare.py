"""Graft candidate views onto the exact frozen control packets for a paired experiment."""

import argparse
import json
from pathlib import Path


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("controls", "candidate", "out"):
        cli.add_argument("--" + arg, type=Path, required=True)
    cli.add_argument("--arms", nargs="+", required=True)
    a = cli.parse_args()
    controls = json.loads(a.controls.read_bytes())
    candidate = json.loads(a.candidate.read_bytes())
    assert len(controls) == len(candidate)
    lookup = {r["id"]: r for r in candidate}
    result = []
    for row in controls:
        q = lookup[row["id"]]
        assert row["question"] == q["question"]
        extra = {arm: q["arms"][arm] for arm in a.arms}
        assert not set(row["arms"]) & set(extra)
        result.append({**row, "arms": {**row["arms"], **extra}})
    a.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
