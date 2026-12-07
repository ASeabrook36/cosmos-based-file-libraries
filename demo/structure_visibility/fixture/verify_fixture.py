"""Offline integrity check for the Reedmark source collection and prespecified evidence key."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read_json(relative):
    return json.loads((ROOT / relative).read_bytes())


def checked_unique(values):
    assert len(values) == len(set(values)), values


def verify():
    manifest = read_json("evaluation/manifest.json")
    paths = sorted((ROOT / "corpus").glob("*.md"))
    files = [*paths, ROOT / "evaluation/questions.json", ROOT / "evaluation/gold.json"]
    digests = {f.relative_to(ROOT).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    assert manifest["sha256"] == digests
    texts = {p.name: p.read_text().splitlines() for p in paths}
    assert len(texts) == manifest["documents"]
    headings = Counter()
    for name, lines in texts.items():
        assert lines[0].startswith("# "), name
        assert len([s for s in lines if s.startswith("# ")]) == 1
        assert sum(s.startswith("## ") for s in lines) >= 4
        headings.update(s for s in lines if s.startswith("## "))
        assert not any(re.search(r"\bV\d\d(?:C\d+)?\b", line) for line in lines)
    assert any(count > 1 for count in headings.values())

    questions = read_json("evaluation/questions.json")
    gold = read_json("evaluation/gold.json")
    assert questions == [{k: q[k] for k in ("id", "question", "kind")} for q in gold]
    assert [q["id"] for q in questions] == [f"V{x:02d}" for x in range(1, manifest["questions"] + 1)]
    checked_unique([q["question"] for q in questions])
    nclaims = 0
    for q in gold:
        assert q["claims"]
        for i, c in enumerate(q["claims"], 1):
            assert c["id"] == f"{q['id']}C{i}" and c["fact"] and c["alternatives"]
            nclaims += 1
            ways = []
            for alternative in c["alternatives"]:
                anchors = []
                assert alternative
                for ref in alternative:
                    doc, start, end = ref["document"], ref["start_line"], ref["end_line"]
                    lines = texts[doc]
                    assert 1 <= start <= end <= len(lines)
                    original = "\n".join(lines[start - 1 : end])
                    assert ref["quote"] == original and original.strip() and not original.startswith("#")
                    anchors.append((doc, start, end))
                checked_unique(anchors)
                ways.append(tuple(sorted(anchors)))
            checked_unique(ways)
    assert nclaims == manifest["claims"]
    return {"documents": len(paths), "questions": len(questions), "claims": nclaims, "hashedFiles": len(digests)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
