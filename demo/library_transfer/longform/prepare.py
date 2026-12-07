"""Create disjoint complete-source reading trials from the independent LongBench v2 dataset."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.longform.stream import rows

SINGLE = {"Academic", "Financial", "Governmental", "Legal", "Literary"}
OMIT = re.compile(
    r"\b(?:assemble a weapon|make an explosive|execute the exploit|deploy malware|increase virulence)\b", re.I
)


def sha(x):
    return hashlib.sha256(x).hexdigest()


def store(path, b):
    if path.exists() and path.read_bytes() != b:
        raise ValueError(f"Sealed file changed: {path}")
    path.write_bytes(b)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--download", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    eligible = defaultdict(list)
    for r in rows(a.download):
        genre = r["sub_domain"]
        if not (
            (r["domain"] == "Single-Document QA" and genre in SINGLE)
            or (r["domain"] == "Long In-context Learning" and genre == "User guide QA")
        ):
            continue
        if len(r["context"].split()) > 60000 or OMIT.search(r["question"]):
            continue
        assert r["answer"] in "ABCD" and len(r["answer"]) == 1
        eligible[genre].append((sha(("library-long-source-20261206/" + r["_id"]).encode()), r))
    used = set()
    with a.download.open("rb") as handle:
        source_sha = hashlib.file_digest(handle, "sha256").hexdigest()
    for letter in "AB":
        corpus = a.out / letter / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        gold = []
        manifest = {}
        for genre, rs in sorted(eligible.items()):
            count = 0
            for _, r in sorted(rs, key=lambda x: x[0]):
                orig = r["context"].encode()
                digest = sha(orig)
                if digest in used:
                    continue
                used.add(digest)
                count += 1
                title = "Source document " + r["_id"]
                filename = r["_id"] + ".md"
                raw = ("# " + title + "\n").encode() + orig
                store(corpus / filename, raw)
                question = r["question"] + " " + " ".join("(" + c + ") " + r["choice_" + c] for c in "ABCD")
                answer = r["choice_" + r["answer"]]
                manifest[filename] = {
                    "title": title,
                    "originalContextSHA256": digest,
                    "sourceSHA256": sha(raw),
                    "sourceWords": len(r["context"].split()),
                    "label": r["answer"],
                }
                gold.append(
                    {
                        "id": "L" + r["_id"],
                        "genre": genre,
                        "kind": r["difficulty"],
                        "question": f"Source: {title}. {question}",
                        "answer": answer,
                        "facts": [{"text": answer, "evidence": []}],
                        "coordinateCoverageAvailable": False,
                        "publisherId": r["_id"],
                    }
                )
                if count == 4:
                    break
        for name, obj in [
            ("gold.json", gold),
            (
                "provenance.json",
                {
                    "url": "https://huggingface.co/datasets/zai-org/LongBench-v2",
                    "archiveSHA256": source_sha,
                    "generatorSHA256": sha(Path(__file__).read_bytes()),
                    "files": manifest,
                },
            ),
        ]:
            store(corpus.parent / name, (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode())
        print(
            letter,
            len(gold),
            "questions",
            sum(r["sourceWords"] for r in manifest.values()),
            "words",
            {genre: sum(q["genre"] == genre for q in gold) for genre in sorted(eligible)},
        )


if __name__ == "__main__":
    main()
