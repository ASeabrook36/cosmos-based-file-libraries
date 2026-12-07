"""Independently audit original HTML heading coverage, upstream offsets and repeated content in the tech notes."""

import gzip
import json
import re
from collections import Counter, defaultdict
from statistics import median

from lxml import html

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_source as src
from demo.library_transfer.reader.engine import tokens


def audit():
    prior_lock = study.read(src.OUT / "selection-lock.json")
    assert all(study.filehash(src.OUT / f) == h for f, h in prior_lock["files"].items())
    pos_stats = Counter()
    note_stats = []
    input_seals = {}
    raw = study.read(src.CACHE / "training_dev_technotes.json")
    clusters = []
    token = re.compile(r"\w+", re.UNICODE)
    for panel, split in [("A", "training"), ("B", "dev")]:
        here = src.OUT / panel
        official_queries = {q["QUESTION_ID"]: q for q in study.read(src.CACHE / (split + "_Q_A.json"))}
        stored_raw = json.loads(gzip.decompress((here / "original-technotes.json.gz").read_bytes()))
        queries = {q["sourceDocument"]: q for q in study.read(here / "questions.json")}
        witness = {q["id"]: q for q in study.read(here / "proof.json")}
        summaries = Counter()
        example = defaultdict(list)
        for ident, p in study.read(here / "files.json").items():
            upstream = p["upstreamId"]
            doc = raw[upstream]
            assert doc == stored_raw[upstream]
            surface = (here / "corpus" / ident).read_bytes().decode()
            assert study.qc.digest(surface.encode()) == p["surfaceSHA256"]
            title_len = p["titlePrefixChars"]
            body = doc["text"]
            # Remove the projection's inserted markup in reverse source order and recover the original detagged body.
            tags = []
            n = title_len
            for rec in p["verifiedHeadings"]:
                a = n + rec["bodyOffset"]
                b = a + len(rec["inserted"])
                assert surface[a:b] == rec["inserted"]
                tags.append((a, b))
                n += b - a
            restored = surface
            for a, b in reversed(tags):
                restored = restored[:a] + restored[b:]
            assert restored[title_len:] == body
            tree = html.fromstring(doc["content"])
            all_heads = tree.xpath("//h1 | //h2 | //h3 | //h4 | //h5 | //h6")
            html_tree = tree.getroottree()
            accepted = {m["xpath"]: m for m in p["verifiedHeadings"]}
            body_norm = src.norm(body)
            norm_lines = {src.norm(line) for line in body.splitlines()}
            for node in all_heads:
                lab = src.norm("".join(node.itertext()))
                if not lab:
                    continue
                path = html_tree.getpath(node)
                if path in accepted:
                    category = "verifiedLineAndDOM"
                    rec = accepted[path]
                    assert src.norm(body[rec["bodyOffset"] :].splitlines()[0]) == lab
                elif lab in norm_lines:
                    category = "lineAmbiguousOrNonmonotone"
                elif lab in body_norm:
                    category = "textPresentButNotIsolatedOnLine"
                else:
                    category = "notLiteralInOfficialDetagging"
                pos_stats[panel, category] += 1
                if len(example[category]) < 4:
                    example[category].append(dict(document=ident, heading=lab, xpath=path))
            words = token.findall(body.casefold())
            shingles = set(zip(*(words[i:] for i in range(5)), strict=False))
            clusters.append((panel, ident, p["role"], shingles))
            if ident not in queries:
                continue
            our = queries[ident]
            ref = witness[our["id"]]
            official = official_queries[our["upstream"]]
            assert ref["gold"] == official and ref["gold"]["DOCUMENT"] == upstream
            a, b = int(official["START_OFFSET"]), int(official["END_OFFSET"])
            assert body[a:b] == official["ANSWER"] and our["question"] == src.question(official)
            chars = []
            for i, j, x, y in ref["witness"]:
                assert surface[i:j] == body[x:y]
                chars.append(body[x:y])
            assert "".join(chars) == re.sub(r"\s+", "", body[a:b])
            summaries["exactOfficialQuestionAndMark"] += 1
            summaries["uniqueLiteralAnswerInSource"] += body.count(official["ANSWER"]) == 1
            summaries["answerTokensExceed300"] += tokens(official["ANSWER"]) > 300
        note_stats.append(dict(panel=panel, counts=dict(summaries), headingExamples=dict(example)))
        input_seals[panel] = study.filehash(here / "original-technotes.json.gz")
    other = []
    all_pairs = 0
    subject_pairs = []
    for left, _a, ar, aset in clusters:
        if left != "A":
            continue
        for right, _b, br, bset in clusters:
            if right != "B":
                continue
            jaccard = len(aset & bset) / max(1, len(aset | bset))
            all_pairs += 1
            other.append(jaccard)
            if ar == br == "question":
                subject_pairs.append(jaccard)
    upstream_mismatches = Counter()
    bad = []
    for name in ("training", "dev"):
        for q in study.read(src.CACHE / (name + "_Q_A.json")):
            if q["ANSWERABLE"] != "Y":
                continue
            body = raw[q["DOCUMENT"]]["text"]
            answer = q["ANSWER"]
            x, y = int(q["START_OFFSET"]), int(q["END_OFFSET"])
            if body[x:y] == answer:
                continue
            if src.norm(body[x:y]) == src.norm(answer):
                reason = "onlyCaseOrWhitespace"
            elif body.count(answer) == 1:
                reason = "uniqueLiteralAtDifferentOffset"
            elif body.count(answer) > 1:
                reason = "literalAtMultipleOffsets"
            else:
                reason = "referenceAnswerNotLiteral"
            upstream_mismatches[name, reason] += 1
            bad.append(dict(split=name, id=q["QUESTION_ID"], mismatch=reason))
    study.write_once(
        src.OUT / "source-audit.json",
        dict(
            sourceLock=study.filehash(src.OUT / "selection-lock.json"),
            upstreamSubsetArchives=input_seals,
            panels=note_stats,
            headingOutcomes=[dict(panel=p, reason=reason, n=n) for (p, reason), n in sorted(pos_stats.items())],
            crossSplitWords=dict(
                comparison="Jaccard of unique original five-word shingles on lowercase detagged body",
                pairs=all_pairs,
                median=median(other),
                maximum=max(other),
                pairsAbovePoint8=sum(z >= 0.8 for z in other),
                questionArticlePairs=len(subject_pairs),
                maximumQuestionArticle=max(subject_pairs),
            ),
            originalReleaseOffsetMismatches=bad,
            offsetCategories=[
                dict(split=p, reason=reason, n=n) for (p, reason), n in sorted(upstream_mismatches.items())
            ],
        ),
    )
    print(pos_stats, upstream_mismatches, "max cross-split body Jaccard", round(max(other), 3), flush=True)


if __name__ == "__main__":
    audit()
