"""Remove both members of any material cross-panel duplicate found by the original-source audit."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study

from .score import ARMS
from .sources import OUT


def freeze():
    audit = study.read(OUT / "source-audit.json")
    excluded = sorted(
        r["doc"]
        for rows in audit["crossPanelTurnDuplication"].values()
        for r in rows
        if r["substantialTurns"] and r["shared"] >= 0.5 * r["substantialTurns"]
    )
    path = OUT / "independence-lock.json"
    if not path.exists():
        assert not (OUT / "results.json").exists()
    study.write_once(
        path,
        dict(
            excludedOriginals=excluded,
            predicate="At least half of original turns with 60 or more normalized characters repeat in the other panel.",
            lockedBeforePrimaryScoring=True,
            sourceAudit=study.filehash(OUT / "source-audit.json"),
            script=study.filehash(Path(__file__)),
        ),
    )
    return excluded


def report():
    excluded = freeze()
    selected = study.read(OUT / "selection.json")["selected"]
    ids = {r["id"] for r in selected if r["original"] in excluded}
    rows = json.loads(gzip.decompress((OUT / "scores.json.gz").read_bytes()))
    result = {}
    for k in sorted({(r["cap"], r["scope"], r["cohort"]) for r in rows}):
        cap, scope, cohort = k
        found = {
            arm: Counter(
                r["same"]
                for r in rows
                if r["id"] not in ids
                and (r["cap"], r["scope"], r["cohort"]) == k
                and r["arm"] == arm
                and r["status"] == "aligned"
            )
            for arm in ARMS
        }
        result[f"{scope}/{cap}/{cohort}"] = {arm: dict(hit=c[True], n=sum(c.values())) for arm, c in found.items()}
    study.write_once(
        OUT / "independence.json",
        dict(excludedQuestionIDs=sorted(ids), results=result, scores=study.filehash(OUT / "scores.json.gz")),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--freeze", action="store_true")
    freeze() if cli.parse_args().freeze else report()
