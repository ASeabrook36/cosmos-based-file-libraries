"""Measure how the publisher's designated support agrees with actual answer support."""

from collections import Counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from .native import ARMS, stage
from .selection import OUT


def gather():
    data = []
    for panel in ("A", "B"):
        root = study.root_for(stage(panel))
        if not (root / "quota-guard.json").exists():
            raise RuntimeError(f"Panel {panel} still awaits independent grading and metered verification")
        study.verify_seal(root)
        grades = study.read(root / "reviews.json")
        assert grades["answersSHA256"] == study.filehash(root / "answers.json")
        selected = {r["id"]: r for r in study.read(OUT / "inputs" / panel / "selection.json")}
        source = {r["id"]: r["results"] for r in study.read(OUT / "results" / panel / "source-scores.json")}
        valid = {r["id"] for r in study.read(OUT / "source-audit" / "reviews.json") if r["status"] == "valid"}
        for r in grades["rows"]:
            uid = r["id"]
            data.append(
                dict(
                    panel=panel,
                    id=uid,
                    paper=selected[uid]["paper"],
                    question=selected[uid]["question"],
                    sourceValid=uid in valid,
                    tier=r["tier"],
                    arm=r["arm"],
                    completeSource=source[uid][r["arm"] + "/900"]["highlights"],
                    correct=r["correct"],
                    supported=r["supported"],
                )
            )
    assert len(data) == 720 and len({(r["id"], r["tier"], r["arm"]) for r in data}) == len(data)
    return data


def summarize(data):
    x = {(r["id"], r["tier"], r["arm"]): r for r in data}
    summaries = []
    pairs = []
    for group in ("all", "source-valid"):
        for tier in ("luna", "sol"):
            for arm in ARMS:
                g = [r for r in data if r["tier"] == tier and r["arm"] == arm and (group == "all" or r["sourceValid"])]
                n = Counter((r["completeSource"], r["supported"]) for r in g)
                summaries.append(
                    [group, tier, arm, len(g), n[True, True], n[True, False], n[False, True], n[False, False]]
                )
                if arm == "authorSection":
                    continue
                changes = Counter()
                for r in g:
                    a = x[r["id"], tier, "authorSection"]
                    changes[
                        int(a["completeSource"]) - int(r["completeSource"]), int(a["supported"]) - int(r["supported"])
                    ] += 1
                for source_delta in (1, 0, -1):
                    pairs.append([group, tier, arm, source_delta, *[changes[source_delta, i] for i in (1, 0, -1)]])
    return summaries, pairs


def examples(data):
    by_key = {(r["id"], r["tier"], r["arm"]): r for r in data}
    ids = sorted({r["id"] for r in data if r["sourceValid"]})
    out = []
    for control in ("fixed500", "matchedSection"):
        for delta in (1, -1):
            options = []
            for uid in ids:
                a = by_key[uid, "sol", "authorSection"]
                diffs = [
                    int(by_key[uid, tier, "authorSection"]["supported"]) - int(by_key[uid, tier, control]["supported"])
                    for tier in ("luna", "sol")
                ]
                if diffs == [delta, delta]:
                    options.append(a)
            if options:
                q = options[0]
                out.append(
                    dict(
                        control=control,
                        delta=delta,
                        candidates=len(options),
                        **{k: q[k] for k in ("id", "panel", "paper", "question")},
                    )
                )
            else:
                out.append(dict(control=control, delta=delta, candidates=0))
    return out


def main():
    data = gather()
    counts, changes = summarize(data)
    cases = examples(data)
    dest = OUT / "results"
    study.write_once(dest / "answer-evidence.json", dict(absolute=counts, paired=changes, twoTierExamples=cases))
    md = [
        "# Published highlights and fully supported scientific-paper answers",
        "A human annotator identified particular supporting paragraphs. Readers can answer from another passage. "
        "They can also miss a qualification with the designated paragraph in view. Answer graders saw the cited "
        "passages and the human reference alternatives. Each row below has one observation per paper.",
        table(
            [
                "Model",
                "Reader",
                "N",
                "Complete highlight and supported answer",
                "Complete highlight only",
                "Supported answer from other or partial highlights",
                "Neither",
            ],
            [r[1:] for r in counts if r[0] == "all"],
        ),
        "## Did better retrieval of the designated paragraph change actual answers?",
        "Each comparison pairs the section reader with another reader on the same paper, question and model. "
        "The source outcome describes the designated complete highlight. The three answer columns count changes "
        "in fully supported answers, including answers based on other valid source passages.",
        table(
            ["Model", "Control", "Change in complete highlight", "Answer gained", "Answer tied", "Answer lost"],
            [[r[1], r[2], {1: "gained", 0: "tied", -1: "lost"}[r[3]], *r[4:]] for r in changes if r[0] == "all"],
        ),
        "## Replay examples",
        "Within the source-valid papers, selection takes the first question ID in stable order where both models "
        "gained or lost against the same control. The candidate counts give the size of each selection pool.",
    ]
    for r in cases:
        direction = "gained" if r["delta"] > 0 else "lost"
        if r["candidates"]:
            md.append(
                f"- Both models {direction} a fully supported answer against `{r['control']}` in "
                f"{r['candidates']} papers. The selected question was “{r['question'].strip()}” "
                f"Replay with `.venv/bin/python -m demo.library_transfer.paper_replication.show "
                f"{r['panel']} {r['id'][:8]} --arms authorSection {r['control']} --full --native`. "
                f"[Original paper](https://arxiv.org/abs/{r['paper']})"
            )
        else:
            md.append(
                f"- There were zero source-valid cases in which both models {direction} against `{r['control']}`."
            )
    (dest / "answer-evidence.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    main()
