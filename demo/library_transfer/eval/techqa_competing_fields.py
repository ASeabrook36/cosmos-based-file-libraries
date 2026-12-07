"""Count naturally competing authored answer fields across all original annotated support notes."""

from collections import Counter, defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_field_pairs as fields
from demo.library_transfer.eval import techqa_source as source


def run():
    raw = study.read(source.CACHE / "training_dev_technotes.json")
    used = {m["upstreamId"] for p in "AB" for m in study.read(source.OUT / p / "files.json").values()}
    stats = []
    cases = []
    memo = {}
    for split in ("training", "dev"):
        eligible = defaultdict(list)
        for q in study.read(source.CACHE / f"{split}_Q_A.json"):
            if q["ANSWERABLE"] != "Y":
                continue
            doc = raw[q["DOCUMENT"]]
            if doc["text"][int(q["START_OFFSET"]) : int(q["END_OFFSET"])] != q["ANSWER"]:
                continue
            if source.SECURITY.search(doc["title"] + doc["text"]) or source.SECURITY.search(source.question(q)):
                continue
            eligible[q["DOCUMENT"]].append(q["QUESTION_ID"])
        counts = Counter()
        for k, qs in eligible.items():
            if k not in memo:
                txt, marks, _, off = source.project(raw[k])
                fs, rels = fields.parse(k, txt, dict(verifiedHeadings=marks, titlePrefixChars=off))
                dest = [f for f in fs if f.role in fields.DESTINATION and txt[f.body : f.end].strip()]
                memo[k] = (len(fs), len(dest), len(set(rels.values())))
            _, named, true = memo[k]
            counts["eligibleDistinctNotes"] += 1
            counts["stillFreshAgainst48QAnd96Distractors"] += k not in used
            if named >= 2:
                counts["twoOrMoreNamedDestinations"] += 1
                counts["freshTwoOrMoreNamedDestinations"] += k not in used
                cases.append(
                    dict(
                        split=split,
                        document=k,
                        alreadyUsed=k in used,
                        questionIds=qs,
                        named=named,
                        uniqueLinkedDestinations=true,
                    )
                )
            if true >= 2:
                counts["twoOrMoreVerifiedDestinations"] += 1
                counts["freshTwoOrMoreVerifiedDestinations"] += k not in used
        stats.append(dict(split=split, **dict(counts)))
    study.write_once(
        fields.OUT / "competing-original-cases.json",
        dict(
            method="Inspect all eligible annotated notes by upstream ID for at least two recognized authored "
            "destination fields, matched or unmatched. Exclude all 144 current study notes for fresh counts. "
            "Selection of competing fields uses source headings alone.",
            freeze=study.filehash(fields.OUT / "freeze.json"),
            splits=stats,
            cases=cases,
        ),
    )
    print(stats, flush=True)


if __name__ == "__main__":
    run()
