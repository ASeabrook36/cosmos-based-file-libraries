"""Choose fresh, already-public original questions independently of their answers and document layout."""

import hashlib
import re
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.longform.prepare import OMIT, SINGLE, sha
from demo.library_transfer.longform.stream import rows

ARCHIVE = Path("/private/tmp/library-public-bench/longbench-v2.json")
OUT = study.RECORDS / "hierarchy-navigation-files"
SEED = "library-native-reading-size-20261206/"
WORDS = re.compile(r"[a-z0-9]+")


def anchors(text):
    w = WORDS.findall(text.lower())
    if len(w) < 65:
        return []
    return [
        tuple(w[i : i + 15])
        for i in (0, len(w) // 6, len(w) // 3, len(w) // 2, 2 * len(w) // 3, 5 * len(w) // 6)
        if i + 15 <= len(w)
    ]


def preparation():
    existing = set()
    ids = set()
    index = defaultdict(set)
    for letter in "AB":
        prior = study.RECORDS / "longform" / letter
        manifest = study.read(prior / "provenance.json")["files"]
        existing.update(r["originalContextSHA256"] for r in manifest.values())
        ids.update(Path(f).stem for f in manifest)
    previous = [*study.RECORDS.glob("**/corpus/*.md"), *(study.TRIAL / "fixture/corpus").glob("*.md")]
    prefixes = set()
    for p in previous:
        if OUT in p.parents:
            continue
        source = p.read_text()
        digest = sha(source.encode())
        if digest in prefixes:
            continue
        prefixes.add(digest)
        for a in anchors(source):
            index[a].add(digest)
    title_path = study.RECORDS / "paper-overviews/selection.json"
    selectors = study.read(title_path) if title_path.is_file() else {}

    def titles(value):
        if isinstance(value, dict):
            if isinstance(value.get("title"), str):
                yield value["title"]
            for item in value.values():
                yield from titles(item)
        if isinstance(value, list):
            for item in value:
                yield from titles(item)

    prior_titles = {" ".join(WORDS.findall(s.lower())) for s in titles(selectors) if len(WORDS.findall(s)) >= 5}
    selected = defaultdict(list)
    excluded = defaultdict(int)
    for row in rows(ARCHIVE):
        g = row["sub_domain"]
        if not ((row["domain"] == "Single-Document QA" and g in SINGLE) or g == "User guide QA"):
            continue
        source = row["context"]
        if len(source.split()) > 60000 or OMIT.search(row["question"]):
            excluded["outside source limits"] += 1
            continue
        raw_sha = sha(source.encode())
        if row["_id"] in ids or raw_sha in existing or raw_sha in prefixes:
            excluded["previous exact source"] += 1
            continue
        w = WORDS.findall(source.lower())
        if any(t in " ".join(w[:950]) for t in prior_titles):
            excluded["previous paper title"] += 1
            continue
        overlaps = set()
        seen = set()
        for k in range(len(w) - 14):
            a = tuple(w[k : k + 15])
            if a not in index or a in seen:
                continue
            seen.add(a)
            candidates = index[a]
            if overlaps & candidates:
                break
            overlaps |= candidates
        else:
            selected[g].append((sha((SEED + row["_id"]).encode()), raw_sha, row))
            continue
        excluded["two previous source excerpts"] += 1
    gold, neutral, manifest = [], [], {}
    used, stems = set(), set()
    for genre, bucket in sorted(selected.items()):
        count = 0
        for _, digest, row in sorted(bucket, key=lambda v: v[0]):
            stem = " ".join(WORDS.findall(row["question"].lower()))
            if digest in used or stem in stems:
                continue
            count += 1
            used.add(digest)
            stems.add(stem)
            q = "H" + row["_id"]
            doc = row["_id"] + ".md"
            path = OUT / "corpus" / doc
            path.parent.mkdir(parents=True, exist_ok=True)
            data = row["context"].encode()
            if path.exists():
                assert path.read_bytes() == data
            else:
                path.write_bytes(data)
            question = row["question"] + " " + " ".join(f"({c}) {row['choice_' + c]}" for c in "ABCD")
            neutral.append({"id": q, "question": question, "document": doc, "genre": genre, "kind": row["difficulty"]})
            answer = row["choice_" + row["answer"]]
            gold.append(
                {
                    "id": q,
                    "question": question,
                    "genre": genre,
                    "kind": row["difficulty"],
                    "answer": answer,
                    "facts": [{"text": f"The selected answer is ({row['answer']}) {answer}"}],
                }
            )
            manifest[doc] = {"originalContextSHA256": digest, "words": len(row["context"].split()), "genre": genre}
            if count == 4:
                break
    with ARCHIVE.open("rb") as f:
        archive_sha = hashlib.file_digest(f, "sha256").hexdigest()
    study.write_once(OUT / "questions.json", neutral)
    study.write_once(OUT / "gold.json", gold)
    study.write_once(
        OUT / "selection.json",
        {
            "sourceArchiveSHA256": archive_sha,
            "selectionCodeSHA256": study.filehash(Path(__file__)),
            "priorOriginals": len(prefixes),
            "priorLongQuestions": len(ids),
            "priorScientificTitles": len(prior_titles),
            "excluded": dict(excluded),
            "eligibleByFamily": {g: len(b) for g, b in sorted(selected.items())},
            "originals": manifest,
            "seed": SEED,
            "questions": len(neutral),
        },
    )
    print(
        "Selected",
        len(neutral),
        "fresh documents",
        [(g, sum(q["genre"] == g for q in neutral)) for g in sorted(selected)],
    )


if __name__ == "__main__":
    preparation()
