"""Summarize source evidence and paired, independently verified answer outcomes for the stronger passage tests."""

import argparse
import hashlib
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.raw_controls import ARMS

from . import study
from .compact_outcomes import metrics
from .raw_prepare import PANELS


def summarize(panel, graded):
    parent = study.root_for(panel)
    target = study.root_for("raw-" + panel)
    design, old = study.verify_seal(parent)
    _, new = study.verify_seal(target)
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    lines = {
        p.relative_to(fixture / "corpus").as_posix(): p.read_text().splitlines()
        for p in (fixture / "corpus").rglob("*")
        if p.is_file()
    }
    raw = {}
    for folder in (parent, target):
        for row in study.read(folder / "reader-packets.json"):
            raw.setdefault(row["id"], {}).update(row["arms"])
    names = [*design["arms"], *ARMS]
    exposure = {}
    examples = defaultdict(dict)
    for a in names:
        rows = []
        families = defaultdict(list)
        for qid, q in gold.items():
            packet = (old if a in design["arms"] else new)[qid][a]
            v = analysis.packet_result(q, packet, lines).get("wholeWitnessesExposed")
            examples[qid][a] = v
            rows.append((packet["tokens"], v))
            if v is not None:
                families[q["genre"]].append(v)
        keyed = [v for _, v in rows if v is not None]
        exposure[a] = dict(
            meanTokens=round(mean(n for n, _ in rows), 1),
            keyedQuestions=len(keyed),
            allKeyedEvidence=sum(keyed),
            byFamily={f: dict(n=len(vs), allKeyedEvidence=sum(vs)) for f, vs in sorted(families.items())},
        )
    result = dict(
        panel=panel,
        scope="confirmed file" if panel == "external-b-scoped" else "whole library",
        documents=len(lines),
        questions=len(gold),
        addresses=study.read(target / "scope-verification.json"),
        sourceExposure=exposure,
        perQuestionEvidence=examples,
    )
    if not graded:
        return result
    data = defaultdict(dict)
    for folder, stored in ((parent, old), (target, new)):
        answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(folder / "answers.json")}
        reviews = study.read(folder / "reviews.json")
        for r in reviews["rows"]:
            tier, qid, arm = r["tier"], r["id"], r["arm"]
            a = answers[tier, qid, arm]
            if arm in data[tier, qid]:
                prev = data[tier, qid][arm]
                assert (
                    prev["caseId"] == r["caseId"]
                    and prev["thread"] == a["thread"]
                    and prev["promptSHA256"] == a["promptSHA256"]
                )
                continue
            data[tier, qid][arm] = {
                **a,
                **r,
                "genre": gold[qid]["genre"],
                "packetTokens": stored[qid][arm]["tokens"],
                "retrievalMs": raw[qid][arm]["retrievalMs"],
            }
    assert len(data) == len(gold) * 2 and all(set(d) == set(names) for d in data.values())
    # B has two questions per named source. The mixed libraries include multi-file questions.
    clusters = (
        {q: q for q in gold} if panel != "external-b-scoped" else {s["id"]: s["fileScope"] for s in result["addresses"]}
    )
    source_sets = {}
    for qid, q in gold.items():
        ds = {
            r["document"]
            for f in q["facts"]
            for variant in [f["evidence"], *f.get("alternatives", [])]
            for r in variant
        }
        source_sets[qid] = "|".join(sorted(ds)) if ds else clusters[qid]
    result["metrics"] = {
        t + "/" + a: metrics([v[a] for (tier, _), v in data.items() if tier == t])
        for t in study.native.MODELS
        for a in names
    }
    result["byFamily"] = {}
    for t in study.native.MODELS:
        for a in names:
            for g in sorted({q["genre"] for q in gold.values()}):
                vs = [r[a] for (ti, qi), r in data.items() if ti == t and gold[qi]["genre"] == g]
                result["byFamily"][t + "/" + a + "/" + g] = dict(n=len(vs), supported=sum(v["supported"] for v in vs))
    result["paired"] = {}
    for candidate in ("structure", "adaptive"):
        if candidate not in names:
            continue
        for control in ("flat", "nearby", *ARMS):
            row = analysis.paired(data, control, candidate, clusters)
            if panel != "external-b-scoped":
                row["referenceSetClusterSensitivity95PP"] = analysis.paired(data, control, candidate, source_sets)[
                    "pairedClusterBootstrap95PP"
                ]
            result["paired"][candidate + " vs " + control] = row
    result["reviewsSHA256"] = {
        folder.name: hashlib.sha256((folder / "reviews.json").read_bytes()).hexdigest() for folder in (parent, target)
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=PANELS)
    parser.add_argument("--graded", action="store_true")
    a = parser.parse_args()
    report = summarize(a.panel, a.graded)
    out = study.root_for("raw-" + a.panel) / ("raw-comparison.json" if a.graded else "raw-exposure.json")
    study.write_once(out, report)
    print(out)
    print({k: v["allKeyedEvidence"] for k, v in report["sourceExposure"].items()})
