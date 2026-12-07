"""Report the predetermined first wave without using its results to change the selector."""

import argparse
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study

from .selector import run, seal


def report(panel):
    out, design, _ = seal(panel)
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    corpus = fixture / "corpus"
    lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
    stage = "menu-" + panel
    with study.context(out, stage):
        run(panel, "first", False, 2)
        meters = sorted((study.native.WORK / "meter").glob("*.json"))
        at_dispatch = study.read(meters[-1])
    rows = [
        study.read(out / "selections" / f"{j['id']}-{j['mode']}.json") for j in design["schedule"] if j["firstWave"]
    ]
    values = {}
    for mode in ("preview", "description"):
        group = [r for r in rows if r["mode"] == mode]
        scores = [analysis.packet_result(gold[r["id"]], r["view"], lines)["wholeWitnessesExposed"] for r in group]
        values[mode] = {
            "questions": len(group),
            "complete": sum(scores),
            "meanOriginalTokens": round(mean(r["view"]["tokens"] for r in group), 1),
            "meanProviderTokens": round(
                mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in group), 1
            ),
            "medianSelectorSeconds": round(median(r["modelMs"] for r in group) / 1000, 2),
            "rejectedIDs": sum(len(r["view"]["rejected"]) for r in group),
        }
    result = {
        "panel": panel,
        "measure": "First wave, source exposure only, one prespecified question per family.",
        "results": values,
    }
    study.write_once(out / "first-wave-verified.json", result)
    print(result, "Latest observed quota window", at_dispatch, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "unscoped"))
    report(p.parse_args().panel)
