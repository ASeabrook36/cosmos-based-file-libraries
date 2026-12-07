"""Retain each publisher answer and its own source proof, including abstentions and differing alternatives."""

from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication import selection as papers

from . import prepare


def labels(q, pub, raw):
    lines, annotated, _ = papers.annotate(pub, raw)
    assert "\n".join(lines).encode() == (prepare.OUT / q["panel"] / "corpus" / q["document"]).read_bytes()
    source = []
    targets = []
    for item, ann in zip(raw["answers"], annotated, strict=True):
        a = item["answer"]
        spans = [s for s in a["extractive_spans"] if s.strip()]
        target = ann["target"]
        if target and target not in targets:
            targets.append(target)
        source.append(
            dict(
                id=item["annotation_id"],
                target=target,
                unanswerable=a["unanswerable"],
                extractive=spans,
                yesNo=a["yes_no"],
                freeform=a["free_form_answer"],
                originalHighlights=a["highlighted_evidence"],
                fullParagraphEvidence=a["evidence"],
                chains=ann["chains"],
                eligible=ann["eligible"],
                paragraphGroups=ann["paragraphGroups"],
            )
        )
    abstentions = sum(a["unanswerable"] for a in source)
    if not targets:
        note = (
            "The publisher provides no positive answer. Accept a clear statement that the available "
            "paper evidence does not establish the requested information. Also accept a complete "
            "substantive answer if the cited original text independently and unambiguously establishes it."
        )
        public = "No positive publisher answer. A grounded qualified abstention or a provable substantive answer is acceptable."
    else:
        public = " OR ".join(" / ".join(a) for a in targets)
        note = (
            "Accept any complete substantive alternative established by the answer's own visible citations, "
            "including passages or wordings different from the published highlights. Each published alternative "
            "stands on its own. Do not require combining annotation alternatives. Published alternatives: " + public
        )
        if abstentions:
            note += (
                " Some annotators called the question unanswerable. Accept a qualified explanation of a "
                "real ambiguity supported by the paper, or a complete grounded positive response."
            )
    flag = (
        "no annotation"
        if not source
        else "abstention only"
        if not targets and abstentions
        else "mixed abstention"
        if abstentions and targets
        else "multiple positive alternatives"
        if len(targets) > 1
        else "positive"
    )
    return dict(
        id=q["id"], question=q["question"], genre=q["topic"], kind=q["kind"], answer=public, facts=[{"text": note}]
    ), dict(id=q["id"], status=flag, annotations=source, alternatives=targets)


def main():
    prepare.choose()
    for panel, split in prepare.PANELS.items():
        root = prepare.OUT / panel
        training = prepare.read(split)
        public, refs = [], {}
        for q in study.read(root / "neutral.json"):
            paper = training[q["paper"]]
            original = next(v for v in paper["qas"] if v["question_id"] == q["id"])
            assert original["question"] == q["question"]
            sample, refs[q["id"]] = labels(q, paper, original)
            public.append(sample)
        target = root / "evaluator"
        target.mkdir(exist_ok=True)
        study.write_once(target / "gold.json", public)
        study.write_once(target / "reference.json", refs)
        study.write_once(
            target / "lock.json",
            dict(
                source=study.filehash(prepare.OUT / "selection-lock.json"),
                orig=study.filehash(root / "neutral.json"),
                code=study.filehash(Path(__file__)),
                gold=study.filehash(target / "gold.json"),
                reference=study.filehash(target / "reference.json"),
            ),
        )
    print("Verified all independent answer and abstention alternatives", flush=True)


if __name__ == "__main__":
    main()
