"""Select a disjoint native-depth panel from category labels and IDs alone."""

import argparse
from pathlib import Path

from quota_cli import digest, encode, load, save
from select_native_depth import REPO, SEED
from select_native_depth import build as initial_selection

SLOTS = {
    "main": ("version_clock", "scope_exception", "table_lookup", "missing_answer"),
    "confirm": ("version_clock", "cross_document", "detail_control", "scope_exception"),
    "reserve": ("version_clock", "detail_control", "detail_control", "missing_answer"),
    "mixed": ("version_clock", "cross_document", "detail_control", "scope_exception"),
}
PREVIOUS = REPO / "demo/source_context/native-depth-selection.json"
PROTOCOL = REPO / "demo/source_context/native-guided-depth-protocol.md"


def build(libraries):
    prior = load(PREVIOUS)
    assert initial_selection(libraries) == prior
    output = {}
    for collection, strata in SLOTS.items():
        previous = prior["cohorts"][collection]
        excluded = {s["id"] for s in previous["selected"]}
        qp = libraries / collection / "evaluation/gold.json"
        labels = [(q["id"], q["category"]) for q in load(qp)]
        selected = []
        for category in strata:
            eligible = [
                (digest("/".join([SEED, collection, category, q]).encode()), q)
                for q, label in labels
                if label == category and q not in excluded
            ]
            key, q = min(eligible)
            selected.append({"id": q, "category": category, "drawSHA256": key})
            excluded.add(q)
        output[collection] = {
            "manifestSHA256": previous["manifestSHA256"],
            "manifest": previous["manifest"],
            "selected": selected,
        }
    return {
        "seed": SEED,
        "priorSelectionSHA256": digest(PREVIOUS.read_bytes()),
        "protocolSHA256": digest(PROTOCOL.read_bytes()),
        "selectorSHA256": digest(Path(__file__).read_bytes()),
        "cohorts": output,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--libraries", type=Path, default=REPO / "demo/source_context/libraries")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    selection = build(a.libraries)
    if a.output.exists():
        assert load(a.output) == selection
    else:
        save(a.output, selection)
    print(encode({c: [r["id"] for r in v["selected"]] for c, v in selection["cohorts"].items()}))


if __name__ == "__main__":
    main()
