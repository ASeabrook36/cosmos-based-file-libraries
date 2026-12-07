"""Run the reserved financial questions on both models only after the frozen source gate passes."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import review_completeness, study
from demo.library_transfer.published_pdf.outcomes import extra
from demo.library_transfer.versioned_library import native as session

from .prepare import HERE, OUT, QUEST, TEMP, read_lines, sha
from .score import CONTROL, unpack
from .search import CAP, PageView

STAGE = study.root_for("filing-scope-native")
ARMS = (*CONTROL, "primary190", "issuer190")
RULES = (
    "Answer the question using only the original filing excerpts supplied. Identify the applicable company, "
    "period, units and numeric operands when they matter. Cite the [S#] excerpts beside the claims that depend "
    "on them. A subsequent annual filing can establish an earlier year's value if it labels that value. "
    "If adequate information is missing, say specifically what is missing. Treat the excerpts as source material, "
    "and use no tools or outside information."
)


def freeze():
    result = study.read(OUT / "hybrid-outcomes.json")
    if not result["passSourceGate"]:
        return False
    if (STAGE / "freeze.json").exists():
        study.verify_seal(STAGE)
        return True
    selection = study.read(OUT / "selection.json")
    qids = set(selection["reserve"])
    assert len(qids) == 30
    cases = {r["financebench_id"]: r for r in read_lines(QUEST)}
    panels = {r["id"]: r["panel"] for r in study.read(OUT / "eval-cohorts.json")}
    audits = {r["id"]: r for r in study.read(OUT / "official-source-validation.json")["rows"]}
    docs = study.read(OUT / "documents.json")
    pages = PageView(docs)
    fixture = STAGE / "fixture"
    packets, gold = [], []
    for qid in sorted(qids):
        q = cases[qid]
        common = dict(id=qid, question=q["question"], genre=panels[qid], kind=q["question_type"])
        reference = str(q["answer"])
        anchors = "\n".join(e["evidence_text"] for e in q["evidence"])
        audit = audits[qid]["reason"] if qid in audits else ""
        instructions = (
            "Answer all material parts of the question with the correct issuer, accounting period and units. "
            "Equivalent source-verified values in comparative financial statements also count. Check the association "
            "of values, dates, units and captions in the excerpts actually shown. Accept a supported correction to a "
            "mistaken reference. Abstaining alone does not supply the requested answer. "
            f"Published reference: {reference}\nOriginal evidence transcribed by the publisher:\n{anchors}"
        )
        if audit:
            instructions += "\nIndependent review of the original source: " + audit
        gold.append({**common, "answer": reference, "facts": [dict(text=instructions, evidence=[])]})
        packet = dict(common)
        for w in (190, 425):
            directory = TEMP / f"hybrid-rank-v2-{w}"
            with gzip.open(directory / (qid + ".json.gz"), "rt") as f:
                captures = json.load(f)["views"]
            for name, view in captures.items():
                arm = name + str(w)
                if arm in ARMS:
                    _, body = unpack(view, pages, docs)
                    packet[arm] = dict(text=body, tokens=view["tokens"], sha=sha(body.encode()))
        assert all(a in packet for a in ARMS)
        packets.append(packet)
    study.write_once(fixture / "gold.json", gold)
    seals = [
        HERE / "protocol.md",
        HERE / "native.py",
        HERE / "search.py",
        HERE / "score.py",
        OUT / "selection.json",
        OUT / "hybrid-outcomes.json",
        OUT / "official-source-validation.json",
        OUT / "hybrid-search-190.json",
        OUT / "hybrid-search-425.json",
        Path(session.__file__),
    ]
    study.design(
        SimpleNamespace(stage=STAGE.name, arms=list(ARMS), cap=CAP, reuse_baselines=None, seal_file=seals),
        STAGE,
        fixture,
    )
    study.write_once(STAGE / "packets.json", packets)
    study.write_once(
        STAGE / "freeze.json",
        dict(designSHA256=study.filehash(STAGE / "design.json"), packetsSHA256=study.filehash(STAGE / "packets.json")),
    )
    return True


def summarize():
    _, packets = study.verify_seal(STAGE)
    reviews = {(r["id"], r["tier"], r["arm"]): r for r in study.read(STAGE / "reviews.json")["rows"]}
    arms = defaultdict(lambda: defaultdict(list))
    support = defaultdict(dict)
    for a in study.read(STAGE / "answers.json"):
        q, t, k = a["id"], a["tier"], a["arm"]
        vote = reviews[q, t, k]
        src = packets[q]
        ux = Counter(a["usage"])
        rejected, _ = extra(STAGE, a["receipt"])
        ux.update(rejected)
        row = dict(
            supported=bool(vote["supported"] and not a["failed"]),
            correct=bool(vote["correct"] and not a["failed"]),
            failed=a["failed"],
            input=ux["input_tokens"],
            output=ux["output_tokens"],
            cached=ux["cached_input_tokens"],
            source=src[k]["tokens"],
            seconds=a["elapsedMs"] / 1000 if a["elapsedMs"] is not None else None,
        )
        support[q, t][k] = row["supported"]
        for g in ("all", t, "panel-" + src["genre"], src["kind"]):
            arms[g][k].append(row)
    groups = {
        g: {
            k: dict(
                n=len(rs),
                **{m: sum(r[m] for r in rs) for m in ("supported", "correct", "failed")},
                **{m: mean(r[m] for r in rs) for m in ("input", "cached", "output", "source")},
                medianSeconds=median(r["seconds"] for r in rs if r["seconds"] is not None),
            )
            for k, rs in ss.items()
        }
        for g, ss in arms.items()
    }
    rng = np.random.default_rng(816049)
    draws = np.zeros((10000, len(ARMS)))
    for g in "AB":
        ids = [q for q, v in packets.items() if v["genre"] == g]
        matrix = np.array([[sum(support[q, t][a] for t in study.native.MODELS) for a in ARMS] for q in ids])
        draws += matrix[rng.integers(len(ids), size=(len(draws), len(ids)))].sum(axis=1)
    delta = (draws[:, 4] - draws[:, :4].max(axis=1)) / (2 * len(packets))
    study.write_once(
        STAGE / "results.json",
        dict(
            groups=groups,
            paired95VsBestOrdinaryPP=np.quantile(100 * delta, [0.025, 0.975]).tolist(),
            inputs={k: study.filehash(STAGE / k) for k in ("freeze.json", "answers.json", "reviews.json")},
        ),
    )


def run(workers, freeze_only):
    with patch.object(study.native, "INSTRUCTION", RULES), patch.object(session.reader, "ARMS", ARMS):
        if not freeze():
            print("Source gate did not pass. No native sessions were requested.")
            return
        if freeze_only:
            return
        with study.context(STAGE, STAGE.name), review_completeness.validate_batches(STAGE):
            assert study.native.live.USAGE_CEILING == 90
            if not (STAGE / "answers.json").exists():
                session.answers(STAGE, workers, True)
            session.answers(STAGE, workers, False)
            if not (STAGE / "reviews.json").exists():
                study.grades(STAGE, True, workers)
            study.grades(STAGE, False, workers)
            summarize()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", choices=[1, 2], type=int, default=1)
    p.add_argument("--freeze-only", action="store_true")
    args = p.parse_args()
    run(args.workers, args.freeze_only)
