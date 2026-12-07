"""Independent source-side mapping of multi-paragraph QASPER annotations and original section names."""

import itertools
import json
import re
from collections import Counter, defaultdict
from .freeze import annotation, norm, save, sha
from .select import OUT, read


def searchable(lines):
    parts, offsets = [], []
    for n, line in enumerate(lines, 1):
        m = re.match(r"^#{1,6} ", line)
        offset = m.end() if m else 0
        if parts:
            parts.append(" ")
            offsets.append(None)
        parts.append(line[offset:])
        offsets.extend((n, i) for i in range(offset, len(line)))
    return "".join(parts), offsets


def literal(text, body, offsets, allowed):
    start = 0
    matches = []
    while (a := body.find(text, start)) != -1:
        end = a + len(text)
        start = a + 1
        positions = [loc for loc in offsets[a:end] if loc is not None]
        chunks = []
        for n, cs in itertools.groupby(positions, key=lambda z: z[0]):
            indices = [i for _, i in cs]
            chunks.append([n, indices[0], indices[-1] + 1])
        if chunks and all(n in allowed for n, _, _ in chunks):
            matches.append(chunks)
    return matches


def locate(raw, lines, look, body, offsets):
    base = annotation(raw, lines, look)
    allowed = {n for group in base["paragraphGroups"] for n in group}
    groups = []
    for item in dict.fromkeys(norm(x) for x in raw["answer"]["highlighted_evidence"] if norm(x)):
        groups.append(literal(item, body, offsets, allowed))
    touched = {n for options in groups for chain in options for n, _, _ in chain}
    base["chains"] = groups
    base["eligible"]["highlights"] = (
        bool(groups)
        and all(groups)
        and base["eligible"]["paragraphs"]
        and all(any(n in touched for n in group) for group in base["paragraphGroups"])
    )
    return base


def main():
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    old = {q["id"]: q for q in json.loads((OUT / "gold.json").read_text())}
    gold = {}
    for split in ("train", "dev"):
        papers = read(split)
        for row in (r for r in rows if r["split"] == split):
            x = old[row["id"]]
            lines = (OUT / "corpus" / x["document"]).read_text().splitlines()
            look = defaultdict(list)
            for i, line in enumerate(lines, 1):
                look[re.sub(r"^#{1,6} ", "", line)].append(i)
            q = next(q for q in papers[row["paper"]]["qas"] if q["question_id"] == row["id"])
            body, offsets = searchable(lines)
            selected = {a["annotation"] for a in x["annotations"]}
            fresh = [locate(a, lines, look, body, offsets) for a in q["answers"] if a["annotation_id"] in selected]
            for mode in ("paragraphs", "highlights", "exactAnswers"):
                assert not any(a["eligible"][mode] for a in x["annotations"]) or any(a["eligible"][mode] for a in fresh)
            gold[row["id"]] = fresh
    save(OUT / "crossline-source-key.json", gold)
    save(
        OUT / "crossline-source-lock.json",
        {
            "originalFreezeSHA256": sha(OUT / "freeze.json"),
            "keySHA256": sha(OUT / "crossline-source-key.json"),
            "evaluatorSHA256": sha(__import__("pathlib").Path(__file__)),
            "rule": "Full normalized publisher highlight must match uninterrupted original text with only authored-heading Markdown prefixes removed. Every member of a multiline match must appear at its exact original location. All matches restricted to publisher-selected paragraphs/headings. Same canonical target and selection.",
        },
    )
    print(
        {
            m: sum(any(a["eligible"][m] for a in anns) for anns in gold.values())
            for m in ("paragraphs", "highlights", "exactAnswers")
        }
    )


if __name__ == "__main__":
    main()
