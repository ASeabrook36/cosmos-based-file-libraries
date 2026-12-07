"""Prepare a predeclared negative control for the ordinary reader using two prose works."""

import argparse
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
SRC = HERE / "source"


def paragraphs(text):
    return [" ".join(s.split()) for s in re.split(r"\n\s*\n", text.strip()) if s.strip()]


def outputs():
    book = (SRC / "pg7256.txt").read_text()
    start = "*** START OF THE PROJECT GUTENBERG EBOOK THE GIFT OF THE MAGI ***"
    end = "*** END OF THE PROJECT GUTENBERG EBOOK THE GIFT OF THE MAGI ***"
    story = paragraphs(book.split(start)[1].split(end)[0])
    assert story[:2] == ["The Gift of the Magi", "by O. Henry"]
    story[0] = "# " + story[0]
    license_body = paragraphs((SRC / "LICENSE-2.0.txt").read_text())
    legal = []
    for para in license_body:
        m = re.match(r"([1-9]\. [^.]+\.)(?: (.+))?$", para)
        if m:
            legal.append("## " + m[1])
            if m[2]:
                legal.append(m[2])
        else:
            legal.append(para)
    legal[0] = "# " + legal[0]
    return {"magi.md": "\n\n".join(story) + "\n", "apache.md": "\n\n".join(legal) + "\n"}


QUESTIONS = [
    (
        "F1",
        "magi.md",
        "How much does Della pay for the watch chain, and how much money does she have left?",
        "The chain costs $21 and she has 87 cents left.",
        ["Twenty-one dollars they took from her for it"],
    ),
    (
        "F2",
        "magi.md",
        "What did Jim sell to buy Della’s combs, and how does that explain his suggestion to put the presents away?",
        "He sold his watch, so he no longer has the watch for the chain Della bought him. "
        "He suggests keeping the gifts for later.",
        ["It was a platinum fob chain", "I sold the watch to get the money to buy your combs"],
    ),
    (
        "A1",
        "apache.md",
        "Under the redistribution section of this license, what notice must someone put on files they have changed?",
        "The modified files must carry a prominent notice stating that they changed the files.",
        ["prominent notices stating that You changed the files"],
    ),
    (
        "A2",
        "apache.md",
        "What two limited uses of the licensor’s names does the license’s trademarks section mention?",
        "Reasonable and customary use to describe the origin of the work and to reproduce "
        "the contents of the NOTICE file.",
        ["reasonable and customary use in describing the origin of the Work"],
    ),
]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    out = outputs()
    records = []
    for qid, doc, q, answer, keys in QUESTIONS:
        needed = []
        for key in keys:
            found = [i for i, s in enumerate(out[doc].splitlines(), 1) if key in s]
            assert len(found) == 1, (qid, key, found)
            needed.extend(found)
        records.append(dict(id=qid, document=doc, question=q, answer=answer, lines=sorted(set(needed))))
    files = {CORPUS / n: s.encode() for n, s in out.items()}
    files[HERE / "questions.json"] = (json.dumps(records, ensure_ascii=False, indent=2) + "\n").encode()
    hashes = {str(f.relative_to(HERE)): hashlib.sha256(b).hexdigest() for f, b in files.items()}
    for f in [*SRC.iterdir(), Path(__file__)]:
        hashes[str(f.relative_to(HERE))] = hashlib.sha256(f.read_bytes()).hexdigest()
    files[HERE / "lock.json"] = (json.dumps(hashes, sort_keys=True, indent=2) + "\n").encode()
    for f, b in files.items():
        if args.verify:
            assert f.read_bytes() == b
        else:
            f.write_bytes(b)
    print("Verified two prose originals and four predeclared questions.")


if __name__ == "__main__":
    main()
