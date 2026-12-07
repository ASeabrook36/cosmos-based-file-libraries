"""Load publisher reference answers only after the source/agent input freeze."""

import json
import tarfile
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import fixtures, prepare, service


def paper_answer(q):
    texts = []
    missing = 0
    for ann in q["answers"]:
        a = ann["answer"]
        if a["unanswerable"]:
            missing += 1
            continue
        value = a["free_form_answer"] or ", ".join(a["extractive_spans"])
        if not value and a["yes_no"] is not None:
            value = "Yes" if a["yes_no"] else "No"
        if value and value not in texts:
            texts.append(value)
    if texts:
        return " OR ".join(texts), "published annotated answers"
    if missing and missing == len(q["answers"]):
        return "The source does not provide enough information to answer the question.", "published unanswerable"
    raise ValueError(f"Missing scientific reference for {q['question_id']}")


def load():
    out = prepare.OUT
    seal = study.read(out / "serving-freeze.json")
    for name, digest in seal.items():
        assert study.filehash(study.ROOT / name) == digest
    neutral = study.read(fixtures.OUT / "neutral.json")
    chosen = {q["upstreamQuestion"] for q in neutral}
    labels = {}
    for x in study.read(fixtures.ARCHIVE / fixtures.FILES[0]):
        if x["id"] in chosen:
            ans = x["qa"]["answer"]
            if ans is None or not str(ans).strip():
                ans = x["qa"]["exe_ans"]
            labels[x["id"]] = (str(ans), "published financial answer")
    with tarfile.open(fixtures.ARCHIVE / fixtures.FILES[1]) as f:
        for split in ("train", "dev"):
            papers = json.load(f.extractfile(f"qasper-{split}-v0.3.json"))
            for p in papers.values():
                for q in p["qas"]:
                    if q["question_id"] in chosen:
                        labels[q["question_id"]] = paper_answer(q)
    with (fixtures.ARCHIVE / fixtures.FILES[2]).open() as f:
        for line in f:
            for q in json.loads(line)["questions"]:
                key = q["question_unique_id"]
                if key in chosen:
                    tag = "gold_label" if q.get("gold_label") in (1, 2, 3, 4) else "writer_label"
                    i = q[tag]
                    assert i in (1, 2, 3, 4)
                    labels[key] = (q["options"][i - 1], "published " + tag)
    assert set(labels) == chosen
    gold = []
    for row in neutral:
        answer, reason = labels[row["upstreamQuestion"]]
        gold.append(
            {
                **{k: row[k] for k in ("id", "genre", "kind", "question")},
                "answer": answer,
                "facts": [{"text": answer}],
                "referenceKind": reason,
            }
        )
    study.write_once(fixtures.OUT / "gold.json", gold)
    files = [study.ROOT / k for k in seal] + [out / "serving-freeze.json"]
    stages = [
        (out, service.ARMS, prepare.RULES),
        (study.root_for("capability-menu-granularity"), service.SUPPLEMENT, prepare.RULES),
        (study.root_for("capability-menu-passages"), ("flat", "nearby"), study.native.INSTRUCTION),
    ]
    for destination, available, rules in stages:
        with patch.object(study.native, "INSTRUCTION", rules):
            study.design(
                SimpleNamespace(
                    stage=destination.name,
                    arms=list(available),
                    cap=service.TOTAL,
                    seal_file=files,
                    reuse_baselines=None,
                ),
                destination,
                fixtures.OUT,
            )
        study.write_once(
            destination / "freeze.json",
            dict(
                designSHA256=study.filehash(destination / "design.json"),
                packetsSHA256=study.filehash(destination / "packets.json"),
                sourceFreezeSHA256=study.filehash(out / "serving-freeze.json"),
            ),
        )
    print("Native schedule and blinded reference sealed", len(gold), flush=True)


if __name__ == "__main__":
    load()
