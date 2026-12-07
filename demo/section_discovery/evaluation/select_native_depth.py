"""Seal sixteen category-stratified questions from the four original source collections."""

import argparse
from pathlib import Path

from quota_cli import digest, encode, load, save

SEED = "native-depth-first-principles-20261203"
STRATA = {
    "main": ("version_clock", "scope_exception", "table_lookup", "missing_answer"),
    "confirm": ("version_clock", "cross_document", "detail_control", "missing_answer"),
    "reserve": ("version_clock", "scope_exception", "table_lookup", "cross_document"),
    "mixed": ("version_clock", "cross_document", "detail_control", "scope_exception"),
}
REPO = Path(__file__).resolve().parents[3]


def build(libraries):
    sets = {}
    for name, groups in STRATA.items():
        study = libraries / name
        mf = study / "evaluation/manifest.json"
        manifest = load(mf)
        gp = study / "evaluation/gold.json"
        qp = study / "evaluation/questions.json"
        assert (
            digest(gp.read_bytes()) == manifest["goldSHA256"] and digest(qp.read_bytes()) == manifest["questionsSHA256"]
        )
        assert {p.name: digest(p.read_bytes()) for p in (study / "corpus").glob("*.md")} == manifest["documents"]
        roster = [(x["id"], x["category"]) for x in load(gp)]
        selected = []
        for category in groups:
            candidates = [(digest("/".join((SEED, name, category, q)).encode()), q) for q, c in roster if c == category]
            key, q = min(candidates)
            selected.append({"id": q, "category": category, "drawSHA256": key})
        sets[name] = {"manifestSHA256": digest(mf.read_bytes()), "manifest": manifest, "selected": selected}
    return {
        "seed": SEED,
        "protocolSHA256": digest((REPO / "demo/source_context/native-depth-protocol.md").read_bytes()),
        "selectorSHA256": digest(Path(__file__).read_bytes()),
        "cohorts": sets,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--libraries", type=Path, default=REPO / "demo/source_context/libraries")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    data = build(a.libraries)
    if a.output.exists():
        assert load(a.output) == data
    else:
        save(a.output, data)
    print(encode({c: [q["id"] for q in s["selected"]] for c, s in data["cohorts"].items()}))


if __name__ == "__main__":
    main()
