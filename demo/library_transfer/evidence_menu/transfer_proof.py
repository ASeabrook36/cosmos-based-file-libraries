"""Use the independent source author's complete alternative proofs as a prespecified source-only sensitivity."""

import argparse
from collections import defaultdict

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for
from demo.library_transfer.geometry import coverage

from . import transfer


def seal():
    main = study.RECORDS / "menu-transfer-evaluator-correction.json"
    paths = [
        study.TRIAL / "evidence_menu/transfer_proof.py",
        study.TRIAL / "geometry/coverage.py",
        study.TRIAL / "minimal_evidence/exposure.py",
        main,
    ]
    result = {
        "geometrySeal": coverage.GEOMETRY_SEAL,
        "inputs": {str(p.relative_to(study.ROOT)): study.filehash(p) for p in paths},
        "measure": "Complete original support for the whole question from independently known source proofs. "
        "Count answers with no complete key separately alongside the full panel denominator. "
        "Compare the same six frozen source packets. Include both raw wins and losses against the candidate. "
        "This sensitivity does not replace or alter the promotion screen on the original keys.",
    }
    study.write_once(study.RECORDS / "menu-transfer-independent-proof-design.json", result)


def score():
    seal()
    for p in transfer.PANELS:
        wait_for(study.root_for("menu-transfer-" + p) / "source-freeze.json")
    for p in transfer.PANELS:
        evaluator = coverage.ProofCoverage(p.upper())
        out = study.root_for("menu-transfer-" + p)
        records = study.read(out / "reader-packets.json")
        source = study.ROOT / study.read(study.root_for(p + "-base") / "design.json")["fixture"]
        genres = {q["id"]: q["genre"] for q in study.read(source / "gold.json")}
        pairs = defaultdict(dict)
        per = defaultdict(list)
        for q in records:
            for arm, view in q["arms"].items():
                v = evaluator.score(q["id"], view)
                per[arm].append({"id": q["id"], "complete": v, "tokens": view["tokens"]})
                if v is not None:
                    pairs["source", q["id"]][arm] = {"supported": v, "genre": genres[q["id"]]}
        result = {
            "panel": p,
            "questions": len(records),
            "source": {
                a: {
                    "complete": sum(x["complete"] is True for x in vs),
                    "keyed": sum(x["complete"] is not None for x in vs),
                    "missingKeys": sum(x["complete"] is None for x in vs),
                }
                for a, vs in per.items()
            },
            "paired": {
                a: analysis.paired(pairs, a, transfer.NOTE, {q: q for q in genres})
                for a in (*transfer.PRIMARY, *transfer.SECONDARY)
            },
            "perQuestion": per,
            "freezeSHA256": study.filehash(out / "source-freeze.json"),
        }
        study.write_once(out / "independent-proof-coverage.json", result)
        print(p, result["source"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("seal", "score"))
    (seal if cli.parse_args().action == "seal" else score)()
