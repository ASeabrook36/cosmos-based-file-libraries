"""Blind all nine discordant original TechQA questions for an independent alternative-support reading."""

import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study, techqa_source
from demo.library_transfer.eval import techqa_field_pairs as fields
from demo.library_transfer.eval import techqa_pointer_cost as lean
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens

OUT = fields.OUT / "independent-opening-audit"
RUBRIC = (
    "Read the original forum question and only the attached source excerpt. Decide what a careful answering agent "
    "could substantiate from that excerpt, including every materially requested fact or action. Grade each card "
    "independently, even when you recognize the same question on other cards. Two excerpts can both pass or both "
    "fail. Accept alternative documented answers when responsive. Do not rely on external knowledge, look up "
    "products, guess omitted link contents, or treat an unsupported action as correct. Use full when the visible "
    "source directly supports a usable answer to the material question, partial when it supports a meaningful "
    "part but omits or mismatches a material qualification or action, none when only topic similarity or unrelated "
    "text is present, and indeterminate when the question or excerpt is too ambiguous to classify fairly. Use "
    "a documented pointer to another source as full only if locating that specific source itself answers the "
    "question. Emit an array of {id,decision,reason}, with decision in {full, partial, none, indeterminate}. Give a "
    "short explanation naming facts supplied and, when materially incomplete, the specific missing part. Keep this "
    "source reading independent of the published benchmark answer and any retrieval score."
)


def opaque(tag):
    return hashlib.sha256(("ibm-source-reading-v1/" + tag).encode()).hexdigest()[:20]


def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    field = study.read(fields.OUT / "results.json")
    address = study.read(lean.OUT / "outcomes.json")
    ls = {(r["id"], r["arm"]): r for r in address["rows"]}
    eligible = {
        r["id"] for r in field["rows"] if r["outcomes"]["near125"]["complete"] != ls[r["id"], "pairStart"]["complete"]
    }
    assert len(eligible) == 9
    audit_ids = {r["id"] for r in study.read(techqa_source.OUT / "independent-source-audit.json")["rows"]}
    key = []
    cards = {}
    for p in "AB":
        source = techqa_source.OUT / p
        docs = {
            k: reader.Source(k, (source / "corpus" / k).read_bytes().decode())
            for k in study.read(source / "files.json")
        }
        moved = {r["id"]: r for r in study.read(lean.OUT / f"{p}.json")["cases"] if r["arm"] == "pairStart"}
        original = {r["id"]: r for r in json.loads(gzip.decompress((fields.OUT / p / "openings.json.gz").read_bytes()))}
        for q in study.read(source / "questions.json"):
            i = q["id"]
            if i not in eligible:
                continue
            for a, v in (("near125", original[i]["arms"]["near125"]), ("pairStart", moved[i])):
                contents = "\n\n".join(docs[k].card(reader.Span(k, lo, hi)) for k, lo, hi in v["ranges"])
                assert study.qc.digest(contents.encode()) == v["textSHA256"] and tokens(contents) == v["tokens"] <= 300
                card = opaque(i + "/" + a)
                assert card not in cards
                cards[card] = dict(id=card, question=q["question"], excerpt=contents)
                key.append(
                    dict(
                        card=card,
                        id=i,
                        panel=p,
                        arm=a,
                        priorSourceAudit=i in audit_ids,
                        officialComplete=(
                            ls[i, a]["complete"]
                            if a == "pairStart"
                            else next(r["outcomes"][a]["complete"] for r in field["rows"] if r["id"] == i)
                        ),
                        sha256=v["textSHA256"],
                    )
                )
    assert len(cards) == 18 and Counter(s["officialComplete"] for s in key) == {True: 9, False: 9}
    study.write_once(OUT / "key.json", key)
    for name in ("one", "two"):
        sequence = sorted(cards, key=lambda i: opaque(name + "/" + i))
        study.write_once(OUT / f"blind-{name}.json", dict(rubric=RUBRIC, cards=[cards[i] for i in sequence]))
    study.write_once(
        OUT / "protocol.json",
        dict(
            design=(
                "Secondary conditional source reading of all nine questions where original near125 and verified field "
                "start differed according to complete published witness exposure. Independent reviewers see only "
                "physical question/excerpt and the rubric, in independently permuted orders. No reference answer or "
                "retrieval metadata. Retain every decision; report both reviewers and agreement, including the two "
                "queries that overlap the earlier source-only validity sample. Do not extrapolate conditional "
                "accuracy to the remaining 39 queries."
            ),
            code=study.filehash(Path(__file__)),
            source=study.filehash(fields.OUT / "results.json"),
            pointer=study.filehash(lean.OUT / "outcomes.json"),
            key=study.filehash(OUT / "key.json"),
            forms={k: study.filehash(OUT / f"blind-{k}.json") for k in ("one", "two")},
            cases=len(eligible),
            overlappingPriorIndependentValiditySample=len(eligible & audit_ids),
        ),
    )


def score():
    protocol = study.read(OUT / "protocol.json")
    assert study.filehash(OUT / "key.json") == protocol["key"]
    key = study.read(OUT / "key.json")
    votes = {}
    for reviewer in ("one", "two"):
        assert study.filehash(OUT / f"blind-{reviewer}.json") == protocol["forms"][reviewer]
        forms = study.read(OUT / f"blind-{reviewer}.json")["cards"]
        review = study.read(OUT / f"review-{reviewer}.json")
        assert len(forms) == len(review) == 18 and {s["id"] for s in forms} == {s["id"] for s in review}
        assert all(s["decision"] in ("full", "partial", "none", "indeterminate") and s["reason"] for s in review)
        votes[reviewer] = {r["id"]: r for r in review}
    rows = [{**r, "one": votes["one"][r["card"]], "two": votes["two"][r["card"]]} for r in key]
    summary = []
    for first_review in ("include", "exclude"):
        subset = [r for r in rows if first_review == "include" or not r["priorSourceAudit"]]
        for a in ("pairStart", "near125"):
            items = [r for r in subset if r["arm"] == a]
            summary.append(
                dict(
                    priorSourceAudit=first_review,
                    arm=a,
                    n=len(items),
                    originalFullSourceSpan=sum(r["officialComplete"] for r in items),
                    eachReviewer={q: dict(Counter(r[q]["decision"] for r in items)) for q in ("one", "two")},
                    bothFull=sum(r["one"]["decision"] == r["two"]["decision"] == "full" for r in items),
                    exactVoteAgreement=sum(r["one"]["decision"] == r["two"]["decision"] for r in items),
                    fullVsOtherAgreement=sum(
                        (r["one"]["decision"] == "full") == (r["two"]["decision"] == "full") for r in items
                    ),
                )
            )
    study.write_once(
        OUT / "results.json",
        dict(
            sealed=study.filehash(OUT / "protocol.json"),
            reviews={q: study.filehash(OUT / f"review-{q}.json") for q in ("one", "two")},
            summary=summary,
            rows=rows,
        ),
    )
    print(summary, flush=True)


if __name__ == "__main__":
    import sys

    (score if "score" in sys.argv else prepare)()
