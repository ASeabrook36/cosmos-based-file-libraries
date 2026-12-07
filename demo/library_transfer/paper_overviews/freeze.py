"""Project public original papers and locate human evidence without any retriever decisions."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from .select import ARCHIVE, OUT, read, select

HERE = Path(__file__).parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    b = json.dumps(x, ensure_ascii=False, indent=2) + "\n"
    if p.exists() and p.read_text() != b:
        raise RuntimeError(f"Refusing to overwrite {p}")
    if not p.exists():
        p.write_text(b)


def norm(x):
    return " ".join((x or "").split())


def project(paper):
    lines = ["# " + norm(paper["title"]), "## Abstract", norm(paper["abstract"])]
    for s in paper["full_text"]:
        if s["section_name"]:
            lines.append("## " + norm(s["section_name"]))
        lines.extend(norm(p) for p in s["paragraphs"] if norm(p))
    figs = [norm(f["caption"]) for f in paper["figures_and_tables"] if norm(f["caption"])]
    if figs:
        lines.extend(["## Figure and table captions", *figs])
    return lines


def occurrence(s, locs, lines):
    options = []
    for n in locs:
        text = lines[n - 1]
        start = 0
        while (k := text.find(s, start)) >= 0:
            options.append([n, k, k + len(s)])
            start = k + len(s)
    return options


def annotation(a, lines, look):
    e = a["answer"]
    ans = [norm(s) for s in e["extractive_spans"]] or ([norm(e["free_form_answer"])] if e["free_form_answer"] else [])
    paragraphs, missing = [], []
    for value in dict.fromkeys(map(norm, e["evidence"])):
        options = look.get(value, [])
        if not options or value.startswith("FLOAT SELECTED"):
            missing.append(value[:140])
        else:
            paragraphs.append(options)
    evidence_lines = sorted({n for group in paragraphs for n in group})
    highlights = [
        occurrence(t, evidence_lines, lines) for t in dict.fromkeys(map(norm, e["highlighted_evidence"])) if t
    ]
    matched = {n for opt in highlights for n, _, _ in opt}
    labels = {
        "paragraphs": bool(paragraphs) and not missing,
        "highlights": bool(highlights)
        and all(highlights)
        and not missing
        and all(any(n in matched for n in group) for group in paragraphs),
        "exactAnswers": bool(e["extractive_spans"]) and not missing,
    }
    spans = [occurrence(x, evidence_lines, lines) for x in ans] if e["extractive_spans"] else []
    labels["exactAnswers"] = bool(labels["exactAnswers"] and all(spans))
    return dict(
        annotation=a["annotation_id"],
        target=ans,
        abstention=e["unanswerable"],
        boolean=e["yes_no"],
        paragraphGroups=paragraphs,
        highlights=highlights,
        answerSpans=spans,
        unlocatedOrFigure=missing,
        eligible=labels,
    )


def main():
    OUT.mkdir(exist_ok=True)
    selection = select()
    save(OUT / "selection.json", selection)
    targets = []
    inputs = {"archive": sha(ARCHIVE), "selection": sha(OUT / "selection.json")}
    corpus = OUT / "corpus"
    corpus.mkdir(exist_ok=True)
    assert inputs["archive"] == "a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a"
    for split in ("train", "dev"):
        docs = read(split)
        for row in (r for r in selection["questions"] if r["split"] == split):
            paper = docs[row["paper"]]
            lines = project(paper)
            name = row["paper"] + ".md"
            path = corpus / name
            b = "\n".join(lines) + "\n"
            if path.exists():
                assert path.read_text() == b
            else:
                path.write_text(b)
            look = defaultdict(list)
            for i, line in enumerate(lines, 1):
                look[line].append(i)
            q = next(q for q in paper["qas"] if q["question_id"] == row["id"])
            anns = [annotation(a, lines, look) for a in q["answers"]]
            canonical = next((a for a in anns if a["target"] and not a["abstention"] and a["boolean"] is None), None)
            same = [a for a in anns if canonical and sorted(canonical["target"]) == sorted(a["target"])]
            targets.append(
                dict(
                    id=row["id"],
                    document=name,
                    target=canonical["target"] if canonical else None,
                    annotations=same,
                    allAnnotationCount=len(anns),
                )
            )
            inputs["corpus/" + name] = sha(path)
    save(OUT / "gold.json", targets)
    inputs["gold"] = sha(OUT / "gold.json")
    for p in [HERE / "select.py", HERE / "freeze.py", HERE / "protocol.md", HERE / "trial.py", HERE / "score.py"]:
        inputs[p.name] = sha(p)
    save(OUT / "freeze.json", inputs)
    from collections import Counter

    print(len(targets), len(inputs), "frozen", sha(OUT / "freeze.json"))
    for m in ("paragraphs", "highlights", "exactAnswers"):
        print(m, Counter(any(a["eligible"][m] for a in t["annotations"]) for t in targets))


if __name__ == "__main__":
    main()
