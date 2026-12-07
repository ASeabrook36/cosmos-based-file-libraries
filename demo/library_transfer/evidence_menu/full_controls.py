"""Compare the same frozen source candidate to genuine full-budget passage control packets."""

from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage

from . import transfer


def assess(panel):
    out = study.root_for("menu-transfer-" + panel)
    parent, baseline = study.verify_seal(study.root_for(panel + "-base"))
    raw = {r["id"]: r["arms"] for r in study.read(study.RECORDS / (panel + "-raw.json"))}
    fixture = study.ROOT / parent["fixture"]
    corpus = fixture / "corpus"
    gold = {r["id"]: r for r in study.read(fixture / "gold.json")}
    lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
    independent = ProofCoverage(panel.upper())
    allrows = defaultdict(list)
    pairs = defaultdict(lambda: defaultdict(dict))
    for r in study.read(out / "reader-packets.json"):
        q = r["id"]
        arms = {
            transfer.NOTE: r["arms"][transfer.NOTE],
            **{a: baseline[q][a] for a in ("flat", "nearby", "structure")},
            **{a: raw[q][a] for a in ("raw425", "raw425_neighbor", "raw_multiscale")},
        }
        for a, v in arms.items():
            official = analysis.packet_result(gold[q], v, lines).get("wholeWitnessesExposed")
            proof = independent.score(q, v)
            allrows[a].append(dict(id=q, original=official, independent=proof, tokens=v["tokens"]))
            for source, complete in (("original", official), ("independent", proof)):
                if complete is not None:
                    pairs[source]["source", q][a] = {"genre": gold[q]["genre"], "supported": complete}
    summary = {
        a: {
            "questions": len(x),
            "meanTokens": round(mean(r["tokens"] for r in x), 1),
            **{k: {"keyed": sum(r[k] is not None for r in x), "complete": sum(r[k] is True for r in x)} for k in pairs},
        }
        for a, x in allrows.items()
    }
    result = {
        "scope": "All whole-library raw controls at 900 actual rendered-token cap; the candidate returns only "
        "its affordable ranges. The question-specific token-matched controls are reported separately.",
        "summary": summary,
        "paired": {
            k: {a: analysis.paired(rows, a, transfer.NOTE, {q: q for q in gold}) for a in allrows if a != transfer.NOTE}
            for k, rows in pairs.items()
        },
        "rows": allrows,
    }
    study.write_once(out / "full-budget-source-controls.json", result)
    print(panel, summary, flush=True)


if __name__ == "__main__":
    for panel in transfer.PANELS:
        assess(panel)
