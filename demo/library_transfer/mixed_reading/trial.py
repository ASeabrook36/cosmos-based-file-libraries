"""Capture developmental mixed-library outputs from one content-driven policy and score original proof separately."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare
from demo.library_transfer.linked_tables import reader as linked
from demo.library_transfer.mixed_relationships import evidence, search
from demo.library_transfer.reader import DenseEncoder

from . import reader, sections

ROOT = study.RECORDS / "mixed-reading"
METHODS = ("nearby", "linked-nearby", "authored", "displaced")


def freeze():
    base = Path(__file__).parent
    files = [
        Path(reader.__file__),
        Path(sections.__file__),
        Path(__file__),
        base / "protocol.md",
        search.ROOT / "reader-lock.json",
        search.ROOT / "source-lock.json",
    ]
    study.write_once(
        ROOT / "freeze.json",
        dict(
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
            scope="Development on previously used sources; no validation claim.",
        ),
    )


def run(panel):
    freeze()
    dst = ROOT / panel
    dst.mkdir(exist_ok=True)
    source = search.ROOT / panel
    with patch.object(prepare, "CACHE", search.ROOT / "blobs"):
        lib = search.library(source)
    headings = sections.original_sections(source, lib)
    questions = study.read(source / "questions.json")
    records = {}
    times = []
    with DenseEncoder(prepare.DATA / f"mixed-relationship-index-{panel}.sqlite") as enc:
        ix = reader.Reader(lib, enc, headings)
        try:
            for q in questions:
                qid = q["id"]
                path = source / "whole-library" / (prepare.sha(qid)[:20] + ".json.gz")
                goldfree = outcomes.load(path)["views"]
                views = {}
                for cap in (900, 1900):
                    for m in METHODS:
                        result = ix.search(q["question"], m, cap)
                        times.append(dict(id=qid, method=m, cap=cap, ms=result.pop("ms")))
                        if result["route"] == "nearby":
                            assert result["sha256"] == goldfree[f"nearby/{cap}"]["sha256"]
                        views[f"{m}/{cap}"] = result
                records[qid] = views
            study.write_once(
                dst / "geometry.json",
                dict(
                    documents=len(lib.sources),
                    withHeadings=len(headings),
                    compactSources=sorted(ix.candidates),
                    sections=len(ix.pieces["authored"]),
                ),
            )
        finally:
            ix.close()
    linked.store(dst / "packets.json.gz", records)
    if not (dst / "timings.json.gz").exists():
        linked.store(dst / "timings.json.gz", times)
    study.write_once(
        dst / "complete.json",
        dict(
            packets=study.filehash(dst / "packets.json.gz"),
            source=study.filehash(source / "whole-library/complete.json"),
            geometry=study.filehash(dst / "geometry.json"),
        ),
    )
    print(panel, len(records), flush=True)


def score():
    complete = {p: study.filehash(ROOT / p / "complete.json") for p in "AB"}
    groups = defaultdict(list)
    for p in "AB":
        src = search.ROOT / p
        packet = outcomes.load(ROOT / p / "packets.json.gz")
        texts = outcomes.load(src / "whole-library/sources.json.gz")["texts"]
        for q in study.read(src / "eval/gold.json"):
            row = {k: dict(**evidence.assess(texts, q, v), route=v["route"]) for k, v in packet[q["id"]].items()}
            for g in ("all", p, q["genre"], q["cohort"]):
                groups[g].append(row)
    report = {}
    for g, rows in groups.items():
        report[g] = {}
        for k in rows[0]:
            cells = [v[k] for v in rows]
            cap = k.split("/")[1]
            pairs = [(v[k]["fullProof"], v["nearby/" + cap]["fullProof"]) for v in rows if v[k]["hasPublishedProof"]]
            report[g][k] = dict(
                n=len(rows),
                traceable=len(pairs),
                full=sum(a for a, b in pairs),
                wins=sum(a and not b for a, b in pairs),
                losses=sum(b and not a for a, b in pairs),
                linked=sum(x["route"] == "linked" for x in cells),
                section=sum(x["route"] in ("authored", "displaced") for x in cells),
                meanEvidence=mean(x["sourceTokens"] for x in cells),
            )
    study.write_once(ROOT / "source-results.json", dict(developmental=True, complete=complete, groups=report))
    print(report["all"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "run", "score"))
    cli.add_argument("panel", nargs="?", choices="AB")
    a = cli.parse_args()
    if a.action == "run" and a.panel:
        run(a.panel)
    elif a.action == "freeze":
        freeze()
    elif a.action == "score":
        score()
    else:
        cli.error("Choose a panel")
