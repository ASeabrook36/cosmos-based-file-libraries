"""Replay sealed comparisons while treating an absent source key as missing data."""

import argparse
from unittest.mock import patch

from demo.library_transfer import analysis
from demo.library_transfer.evidence_menu import transfer

from . import raw_unscoped_extensions, study
from .compact_finish import wait_for

SOURCE_SCORER = analysis.packet_result


def located(question, view, lines):
    result = SOURCE_SCORER(question, view, lines)
    return result or {"wholeWitnessesExposed": None, "keyedDocumentsExposed": None}


def seal():
    reg = study.RECORDS / "menu-transfer-preregistration.json"
    manifest = study.RECORDS / "evidence-geometry/source-lock.json"
    assert study.filehash(reg) == "bbdd413394be193a64c8befe9545ac1a1e090bdc402ae2b42605e5903bbb5897"
    assert study.filehash(manifest) == "5686b702c6610f896b9601f5e1236708f5d28af378c45d375bf898c5e843d301"
    result = {
        "originalPreregistrationSHA256": study.filehash(reg),
        "correctionSHA256": study.filehash(study.HERE / "optional_coordinates.py"),
        "reason": "Before either standalone candidate score or native outcome was opened, the original source "
        "author confirmed that published reference answers may omit coordinates. The shared source scorer "
        "returns an empty map for such questions. Preserve all original scores and explicitly store "
        "null in place of the absent metric; exclude only unkeyed rows from the primary source denominator. "
        "Every question stays in native accuracy and support grading.",
        "independentProofSensitivity": "Also report complete visible proof on separately source-annotated questions "
        "from the author's sealed evidence geometry manifest, using every complete known sufficient variant. "
        "Show the result alongside the original-coordinate promotion screen, with an independent denominator. "
        "The official primary screen and its two controls remain as preregistered.",
        "independentManifestSHA256": study.filehash(manifest),
    }
    study.write_once(study.RECORDS / "menu-transfer-evaluator-correction.json", result)


def run(action, workers):
    seal()
    if action == "seal":
        return
    with patch.object(analysis, "packet_result", located):
        if action == "menu-source":
            for p in transfer.PANELS:
                if not (study.root_for("menu-transfer-" + p) / "source-freeze.json").exists():
                    transfer.packets(p)
            transfer.gate()
        else:
            for previous in ("raw-external-b-scoped", "raw-unscoped"):
                wait_for(study.root_for(previous) / "raw-comparison.json")
            for p in transfer.PANELS:
                raw_unscoped_extensions.serve(p, workers)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("seal", "menu-source", "raw-native"))
    p.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    a = p.parse_args()
    run(a.action, a.workers)
