"""Check where the literal field-role relation exists, independently of any scored question or answer."""

import json
import re
import tarfile
from collections import Counter, defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_field_pairs as rule
from demo.library_transfer.eval import techqa_source as source


def source_fields(docid, title, sections):
    # The cross-family census needs exact source heading labels, level and whether the field has a body.
    # Only the IBM notes use the scored rendering; the other corpora are a structural eligibility census.
    header = "# " + title + "\n"
    body = []
    original = 0
    marks = []
    for n, (level, label, has_body) in enumerate(sections):
        marker = "#" * min(level, 6) + " "
        raw = label + "\n" + ("Body\n" if has_body else "")
        marks.append(
            dict(
                tag="h" + str(min(level, 6)),
                label=label,
                xpath=f"/source/heading/{n}",
                bodyOffset=original,
                inserted=marker,
            )
        )
        body.append(marker + raw)
        original += len(raw)
    return rule.parse(docid, header + "".join(body), dict(verifiedHeadings=marks, titlePrefixChars=len(header)))


def run():
    root = source.CACHE.parent
    raw = study.read(source.CACHE / "training_dev_technotes.json")
    held = {m["upstreamId"] for p in "AB" for m in study.read(source.OUT / p / "files.json").values()}
    ids = [
        k
        for k, v in raw.items()
        if k not in held
        and v["title"].strip()
        and v["text"].strip()
        and not source.SECURITY.search(v["title"] + v["text"])
    ]
    selected = sorted(ids, key=lambda k: source.order("reach-only-fresh-v1/" + k))[:512]
    assert len(selected) == 512
    observations = []

    def append(family, key, fields, pairs):
        cases = Counter((a.label, b.label) for a, b in pairs.items())
        observations.append(
            dict(
                family=family,
                id=key,
                fields=len(fields),
                triggerFields=sum(f.role in rule.TRIGGER for f in fields),
                destinationFields=sum(f.role in rule.DESTINATION for f in fields),
                resolvedPairs=len(pairs),
                pairs=[dict(trigger=a, destination=b, count=n) for (a, b), n in sorted(cases.items())],
            )
        )

    for k in selected:
        doc = raw[k]
        text, marks, _, prefix = source.project(doc)
        fs, pairs = rule.parse(k, text, dict(verifiedHeadings=marks, titlePrefixChars=prefix))
        append("routine-IBM-support", k, fs, pairs)
    government = root / "d2-doc.json"
    d2 = study.read(government)["doc_data"]
    for agency, docs in d2.items():
        for k, v in docs.items():
            text = v["doc_text"]
            entry = {}
            for r in v["spans"].values():
                h = re.fullmatch(r"h([1-6])", r["tag"])
                if h:
                    entry[r["start_sp"]] = (int(h[1]), r["text_sp"].strip(), r["end_sp"])
            heads = sorted(entry)
            items = [
                (
                    entry[a][0],
                    entry[a][1],
                    bool(text[entry[a][2] : (heads[j + 1] if j + 1 < len(heads) else len(text))].strip()),
                )
                for j, a in enumerate(heads)
            ]
            fs, pairs = source_fields(k, v["title"], items)
            append("US-government/" + agency, agency + "/" + k, fs, pairs)
    papers = root / "qasper.tgz"
    with tarfile.open(papers) as f:
        for fname in ("qasper-train-v0.3.json", "qasper-dev-v0.3.json"):
            data = json.load(f.extractfile(fname))
            for k, v in data.items():
                seq = []
                for section in v["full_text"]:
                    label = (section["section_name"] or "").strip()
                    if label:
                        path = label.split(" ::: ")
                        seq.append((1 + len(path), path[-1], any(bool(p.strip()) for p in section["paragraphs"])))
                fs, pairs = source_fields(k, v["title"], seq)
                append("published-QASPER", k, fs, pairs)
    grouped = defaultdict(list)
    for r in observations:
        grouped[r["family"]].append(r)
        if r["family"].startswith("US-government/"):
            grouped["US-government"].append(r)
    summary = []
    for f, rows in sorted(grouped.items()):
        assert len({r["id"] for r in rows}) == len(rows)
        summary.append(
            dict(
                family=f,
                documents=len(rows),
                withAnyHeading=sum(r["fields"] > 0 for r in rows),
                withLiteralTrigger=sum(r["triggerFields"] > 0 for r in rows),
                withLiteralDestination=sum(r["destinationFields"] > 0 for r in rows),
                withUsablePair=sum(r["resolvedPairs"] > 0 for r in rows),
                pairs=sum(r["resolvedPairs"] for r in rows),
            )
        )
    study.write_once(
        rule.OUT / "role-reach.json",
        dict(
            freeze=study.filehash(rule.OUT / "freeze.json"),
            method="No questions, ranks or answer labels used. Sample 512 notes by fixed source-ID hash from routine "
            "IBM support notes excluding the 144 original study notes. Census original Doc2Dial guidance and "
            "the two public QASPER paper splits. Official heading tags or publisher paths and body presence supply "
            "cross-family roles. Multiple revisions remain distinct in the government census. These figures describe "
            "the published collections. Their mixture does not represent a customer file library.",
            eligibleFreshIBMNotes=len(ids),
            otherSourceSHA256={str(p.name): study.filehash(p) for p in [government, papers]},
            summary=summary,
            records=observations,
        ),
    )
    print(summary, flush=True)


if __name__ == "__main__":
    run()
