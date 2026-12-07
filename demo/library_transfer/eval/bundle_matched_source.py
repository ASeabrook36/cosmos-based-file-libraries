"""Evaluate exact source coverage at the grouped reader's realized allowance, after both native trials."""

from collections import defaultdict
from contextlib import closing
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine

from . import source_clustered, study

OUT = study.root_for("bundle-standalone-matched-source")
ARMS = source_clustered.FULL


def compile_packets(panel, encoder):
    out = study.root_for(panel + "-bundle")
    design, packets = study.verify_seal(out)
    path = OUT / (panel + "-views.json")
    if path.exists():
        return study.read(path)
    fixture = study.ROOT / design["fixture"]
    documents = {
        p.relative_to(fixture / "corpus").as_posix(): (study.filehash(p), p.read_text().splitlines())
        for p in (fixture / "corpus").rglob("*.md")
    }
    views = []
    with closing(Engine(fixture / "corpus", encoder)) as engine, closing(RawReader(engine)) as raw:
        for q, row in packets.items():
            candidate = row["bundle760"]
            cap = candidate["tokens"]
            matched = {}
            for arm in ARMS:
                getter = engine if arm in ("flat", "nearby") else raw
                v = getter.packet(row["question"], arm, cap)
                study.check_sources(v, documents, cap)
                matched[arm] = {k: v[k] for k in ("text", "sources", "tokens")}
            views.append({"id": q, "cap": cap, "matched": matched})
    study.write_once(path, views)
    return views


def run():
    source, summaries, seals = {}, {}, {}
    rows = defaultdict(dict)
    measurements = defaultdict(list)
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as encoder:
        for panel in ("u1", "u2"):
            compile_packets(panel, encoder)
            seals[panel] = study.filehash(OUT / (panel + "-views.json"))
    study.write_once(OUT / "views-freeze.json", seals)
    for panel in ("u1", "u2"):
        verifier = ProofCoverage(panel.upper())
        design, originals = study.verify_seal(study.root_for(panel + "-bundle"))
        fixture = study.ROOT / design["fixture"]
        by_id = {q["id"]: q["sourceDocument"] for q in study.read(fixture / "candidates.json")}
        sums = defaultdict(list)
        for item in study.read(OUT / (panel + "-views.json")):
            q = item["id"]
            row = originals[q]
            assert q not in source
            source[q] = by_id[q]
            for arm, view in {**item["matched"], "bundle760": row["bundle760"]}.items():
                assert view["tokens"] <= item["cap"]
                complete = verifier.score(q, view)
                sums[arm].append(complete)
                measurements[arm].append(view["tokens"])
                if complete is not None:
                    rows["source", q][arm] = {"genre": row["genre"], "supported": complete}
        summaries[panel] = {
            a: {"complete": sum(bool(x) for x in v), "scorable": sum(x is not None for x in v), "total": len(v)}
            for a, v in sums.items()
        }
    result = {
        "scope": "Descriptive source-only follow-up after both native trials. The same plain readers receive "
        "the exact actual per-question token allowance consumed by the 760-token grouped reader. All packets "
        "were frozen before checking the independently sealed original-source keys. No new answer jobs.",
        "geometrySeal": study.filehash(study.root_for("evidence-geometry") / "source-lock.json"),
        "viewsSHA256": seals,
        "panels": summaries,
        "meanRenderedTokens": {a: round(mean(v), 1) for a, v in measurements.items()},
        "paired": {a: analysis.paired(rows, a, "bundle760", source) for a in ARMS},
    }
    study.write_once(OUT / "source-results.json", result)
    print(result["panels"], result["meanRenderedTokens"], flush=True)


if __name__ == "__main__":
    run()
