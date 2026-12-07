"""Seal choices before grading and attribute the exact observed native paths to the fixed router."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.routing.policy import choose, features


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("action", choices=["freeze", "score"])
    c.add_argument("--model", required=True, type=Path)
    c.add_argument("--stage", required=True)
    c.add_argument(
        "--interactive", help="Replay an equivalent native interactive sibling after its grades are complete"
    )
    a = c.parse_args()
    out = study.root_for(a.stage)
    d, packets = study.verify_seal(out)
    config = study.read(a.model)
    assert config["codeSHA256"] == digest(Path(__file__).with_name("policy.py"))
    choices = {}
    for qid, z in packets.items():
        which, score = choose(z["question"], z["nearby"], z["bundle900"], config["model"])
        f = features(z["question"], z["nearby"], z["bundle900"])
        rule = bool(f[0] or f[1] or f[2]) and f[9] >= 0
        choices[qid] = {
            "arm": which,
            "predictedGain": score,
            "simpleIntent": "bundle900" if rule else "nearby",
            "textSHA256": hashlib.sha256(z[which]["text"].encode()).hexdigest(),
        }
    freeze = out / "routing-selection.json"
    sealed = {"policySHA256": digest(a.model), "stageFreeze": digest(out / "freeze.json"), "choices": choices}
    if a.action == "freeze":
        study.write_once(freeze, sealed)
        print(a.stage, len(choices), sum(s["arm"] == "bundle900" for s in choices.values()), "grouped")
        return
    assert sealed == study.read(freeze)
    lookup = study.root_for(a.interactive) if a.interactive else out
    _, alternate = study.verify_seal(lookup)
    for key, row in packets.items():
        for name in ("flat", "nearby", "bundle900"):
            assert (
                row[name]["text"] == alternate[key][name]["text"]
                and row[name]["sources"] == alternate[key][name]["sources"]
            )
    grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(lookup / "reviews.json")["rows"]}
    native = {(r["tier"], r["id"], r["arm"]): r for r in study.read(lookup / "answers.json")}
    fixture = study.ROOT / d["fixture"]
    meta = study.read(fixture / "provenance.json").get("files", {})
    by_source = {}
    if (fixture / "candidates.json").is_file():
        by_source = {q["id"]: q["sourceDocument"] for q in study.read(fixture / "candidates.json")}
    clusters = {}
    rows = {}
    resources = {}
    totals = {}
    for tier, qid, name in grades:
        if name != "nearby":
            continue
        q = packets[qid]
        c = choices[qid]
        titles = [doc for doc, v in meta.items() if q["question"].startswith("Source: " + v["title"] + ". ")]
        clusters[qid] = by_source.get(qid, titles[0] if len(titles) == 1 else qid)
        group = rows.setdefault((tier, qid), {})
        for method, pick in [
            ("flat", "flat"),
            ("nearby", "nearby"),
            ("bundle900", "bundle900"),
            ("router", c["arm"]),
            ("simpleIntent", c["simpleIntent"]),
        ]:
            raw = native[tier, qid, pick]
            g = grades[tier, qid, pick]
            group[method] = {**g, "genre": q["genre"]}
            totals.setdefault(method, []).append(int(g["supported"]))
            u = raw["usage"]
            resources.setdefault(method, []).append(
                (
                    u["input_tokens"] + u["output_tokens"],
                    raw["elapsedMs"] / 1000,
                    raw.get("followupCalls", 0),
                    packets[qid][pick]["tokens"],
                )
            )
    report = {
        "stage": lookup.name,
        "basis": (
            "Exact existing native session and the same blinded grade, selecting one strategy for the whole episode. "
            "Local cost of producing both candidates and the catalogue is additional."
        ),
        "policyAndSource": digest(freeze),
        "supported": {m: [sum(v), len(v)] for m, v in totals.items()},
        "comparisons": {
            f"{variant} vs {b}": paired(rows, b, variant, clusters)
            for variant in ("router", "simpleIntent")
            for b in ("flat", "nearby", "bundle900")
        },
        "resources": {
            m: {
                "meanProviderTokens": round(mean(x[0] for x in vs), 1),
                "medianNativeSeconds": round(median(x[1] for x in vs), 2),
                "followupCalls": sum(x[2] for x in vs),
                "meanOpeningTokens": round(mean(x[3] for x in vs), 1),
            }
            for m, vs in resources.items()
        },
    }
    path = lookup / "routing-results.json"
    path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
