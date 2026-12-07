"""Preregister and score the frozen single-return candidate on two unopened standalone whole-library panels."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for

from .rank_controls import build

PANELS = ("u1", "u2")
NOTE = "ranked_with_notes"
PRIMARY = ("same_ranges_source_index", "multiscale_at_ranked_tokens")
SECONDARY = ("flat_at_ranked_tokens", "nearby_at_ranked_tokens", "wide_at_ranked_tokens")
HERE = Path(__file__).resolve().parent


def seal():
    files = [HERE / x for x in ("transfer-protocol.md", "transfer.py", "reader.py", "rank_controls.py")]
    files.extend(
        [study.TRIAL / "catalogue/packets.py", study.TRIAL / "catalogue/build.py", study.TRIAL / "analysis.py"]
    )
    files.extend(p for module in ("reader", "raw_controls") for p in (study.TRIAL / module).glob("*.py"))
    panels = {}
    for panel in PANELS:
        baseline = study.root_for(panel + "-base")
        fixture = study.ROOT / study.read(baseline / "design.json")["fixture"]
        catalogue = study.root_for(panel + "-catalogue-ingest")
        files.extend(
            [catalogue / "design.json", baseline / "questions.json", baseline / "freeze.json", fixture / "gold.json"]
        )
        source_ids = study.read(catalogue / "design.json")["sourceSHA256"]
        assert source_ids == {
            p.relative_to(fixture / "corpus").as_posix(): study.filehash(p) for p in (fixture / "corpus").rglob("*.md")
        }
        panels[panel] = {
            "files": len(source_ids),
            "questions": len(study.read(baseline / "questions.json")),
            "fixture": str(fixture.relative_to(study.ROOT)),
        }
    d = {
        "panels": panels,
        "primary": list(PRIMARY),
        "secondary": list(SECONDARY),
        "candidate": NOTE,
        "codeAndData": {str(p.relative_to(study.ROOT)): study.filehash(p) for p in sorted(set(files))},
    }
    path = study.RECORDS / "menu-transfer-preregistration.json"
    study.write_once(path, d)
    print("Preregistered", study.filehash(path), panels, flush=True)
    return d


def packets(panel):
    d = seal()
    out = study.root_for("menu-transfer-" + panel)
    baseline = study.root_for(panel + "-base")
    source = study.ROOT / d["panels"][panel]["fixture"] / "corpus"
    catalogue = study.root_for(panel + "-catalogue-ingest")
    wait_for(catalogue / "records.json")
    validate(source, catalogue)
    docs = {
        p.relative_to(source).as_posix(): (study.filehash(p), p.read_text().splitlines()) for p in source.rglob("*.md")
    }
    data = build(source, catalogue / "records.json", study.read(baseline / "questions.json"))
    frozen = []
    for r in data:
        views = {}
        for arm in (NOTE, *PRIMARY, *SECONDARY):
            v = r["arms"][arm]
            max_size = 900 if arm in (NOTE, "same_ranges_source_index") else r["arms"][NOTE]["tokens"]
            study.check_sources(v, docs, max_size)
            views[arm] = {k: v[k] for k in ("text", "tokens", "sources")}
        frozen.append({"id": r["id"], "question": r["question"], "arms": views})
    study.write_once(out / "reader-packets.json", frozen)
    study.write_once(
        out / "source-freeze.json",
        {
            "studySHA256": study.filehash(study.RECORDS / "menu-transfer-preregistration.json"),
            "packetSHA256": study.filehash(out / "reader-packets.json"),
            "catalogueSHA256": study.filehash(catalogue / "records.json"),
        },
    )
    print(panel, "froze", len(frozen), "original source packets with all controls", flush=True)


def score(panel):
    d = seal()
    for other in PANELS:
        wait_for(study.root_for("menu-transfer-" + other) / "source-freeze.json")
    out = study.root_for("menu-transfer-" + panel)
    frozen = study.read(out / "source-freeze.json")
    assert frozen["packetSHA256"] == study.filehash(out / "reader-packets.json")
    fixture = study.ROOT / d["panels"][panel]["fixture"]
    source = fixture / "corpus"
    lines = {p.relative_to(source).as_posix(): p.read_text().splitlines() for p in source.rglob("*.md")}
    gold = {r["id"]: r for r in study.read(fixture / "gold.json")}
    pairs = defaultdict(dict)
    counts = defaultdict(list)
    for r in study.read(out / "reader-packets.json"):
        q = gold[r["id"]]
        for arm, v in r["arms"].items():
            complete = analysis.packet_result(q, v, lines)["wholeWitnessesExposed"]
            counts[arm].append({"id": r["id"], "complete": complete, "tokens": v["tokens"]})
            if complete is not None:
                pairs["source", r["id"]][arm] = {"genre": q["genre"], "supported": complete}
    result = {
        "panel": panel,
        "questions": len(gold),
        "docs": len(lines),
        "sourceFreezeSHA256": study.filehash(out / "source-freeze.json"),
        "source": {
            a: {
                "keyed": sum(v["complete"] is not None for v in rows),
                "complete": sum(bool(v["complete"]) for v in rows),
                "meanSourceTokens": round(mean(v["tokens"] for v in rows), 1),
            }
            for a, rows in counts.items()
        },
        "paired": {a: analysis.paired(pairs, a, NOTE, {q: q for q in gold}) for a in (*PRIMARY, *SECONDARY)},
        "perQuestion": counts,
    }
    study.write_once(out / "source-coverage.json", result)
    print(panel, result["source"], flush=True)
    return result


def gate():
    results = [score(p) for p in PANELS]
    per = {a: [r["paired"][a]["wins"] - r["paired"][a]["losses"] for r in results] for a in PRIMARY}
    promote = all(sum(discordances) > 0 and min(discordances) >= -1 for discordances in per.values())
    decision = {
        "eligibleForNativeConfirmation": promote,
        "pairedNetGainsByPanel": per,
        "inputs": {p: study.filehash(study.root_for("menu-transfer-" + p) / "source-coverage.json") for p in PANELS},
    }
    study.write_once(study.RECORDS / "menu-transfer-promotion.json", decision)
    print("Prespecified source screen", decision, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("seal", "packets", "score", "gate"))
    p.add_argument("--panel", choices=PANELS)
    a = p.parse_args()
    if a.action == "seal":
        seal()
    elif a.action == "gate":
        gate()
    else:
        if not a.panel:
            p.error("--panel required")
        (packets if a.action == "packets" else score)(a.panel)
