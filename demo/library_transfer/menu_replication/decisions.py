"""Compare the original characters that each real interactive reader chose to see."""

import argparse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import bank, opportunity, select


def freeze():
    study.write_once(
        bank.MAIN / "decision-replay-plan.json",
        dict(
            code=study.filehash(Path(__file__)),
            research=study.filehash(bank.MAIN / "freeze.json"),
            measures="Whether the complete original nonwhitespace characters seen changed, were strictly "
            "added, strictly removed, or partly exchanged. Separately count identical original rendered "
            "views including order and references. Describe paired supported-answer wins and losses on "
            "each path for original and fresh data. The character sets measure reader behavior only. "
            "Question-specific and per-family effects cannot be interpreted causally within post-choice groups.",
        ),
    )


def analyze(stage):
    _, packets = study.verify_seal(stage)
    originals = study.ROOT / study.read(stage / "bank.json")["corpus"]
    answers = {(a["id"], a["tier"], a["arm"]): a for a in study.read(stage / "answers.json")}
    grades = study.read(stage / "reviews.json")
    assert grades["answersSHA256"] == study.filehash(stage / "answers.json")
    support = {(r["id"], r["tier"], r["arm"]): r["supported"] for r in grades["rows"]}

    @lru_cache
    def source(doc, sha):
        body = (originals / doc).read_bytes()
        assert study.qc.digest(body) == sha
        body = body.decode()
        return body, opportunity.line_starts(body)

    def visible(uid, tier, arm):
        answer = answers[uid, tier, arm]
        parts = [packets[uid][arm], *[f["packet"] for f in answer["followups"]]]
        seen = set()
        for part in parts:
            for s in part["sources"]:
                doc = s["document"]
                body, starts = source(doc, s["source_sha256"])
                lo, hi = opportunity.original_interval(s, body, starts)
                seen.update((doc, i) for i in range(lo, hi) if not body[i].isspace())
        rendered = "\n\n".join(p["text"] for p in parts)
        return seen, study.qc.digest(rendered.encode())

    rows = []
    for uid in sorted(packets):
        for tier in study.native.MODELS:
            base, base_hash = visible(uid, tier, "static")
            priced, priced_hash = visible(uid, tier, "verified")
            added, removed = len(priced - base), len(base - priced)
            if added and removed:
                classification = "Text exchanged"
            elif added:
                classification = "Verified added text only"
            elif removed:
                classification = "Verified removed text only"
            else:
                classification = "Same source characters"
            assert base_hash != priced_hash or not (added or removed)
            rows.append(
                dict(
                    id=uid,
                    tier=tier,
                    source=packets[uid]["document"],
                    family=packets[uid]["genre"],
                    category=classification,
                    identicalRendering=base_hash == priced_hash,
                    addedCharacters=added,
                    removedCharacters=removed,
                    static=support[uid, tier, "static"],
                    verified=support[uid, tier, "verified"],
                )
            )
    return rows


def summary(rows):
    classes = defaultdict(list)
    for r in rows:
        classes[r["category"]].append(r)
        if r["identicalRendering"]:
            classes["Identical rendered evidence (subset)"].append(r)
        classes["All"].append(r)
    return {
        k: dict(
            n=len(g),
            wins=sum(r["verified"] and not r["static"] for r in g),
            losses=sum(r["static"] and not r["verified"] for r in g),
            static=sum(r["static"] for r in g),
            verified=sum(r["verified"] for r in g),
        )
        for k, g in classes.items()
    }


def main():
    freeze()
    old = analyze(study.root_for("capability-menu-independent"))
    new = analyze(bank.MAIN)
    human = {r["id"] for r in study.read(select.OUT / "original-reference.json") if r["family"] != "contract"}
    assert len(old) == 48 and len(new) == 80
    counts = {
        "Original 24": summary(old),
        "Fresh 32 human": summary([r for r in new if r["id"] in human]),
        "Fresh 40 all": summary(new),
    }
    study.write_once(bank.MAIN / "reading-decisions.json", dict(aggregates=counts, initial=old, replication=new))
    body = [
        "# Did showing the reading options actually change the evidence seen?",
        "Each row compares the same question and model under the two real interactive interfaces. "
        "Every excerpt was reopened against its hashed original. Changes count original nonwhitespace "
        "characters, excluding citation labels. Identical rendered evidence is a subset and additionally "
        "requires identical source text, order and citations. A support difference with identical "
        "evidence cannot be explained by obtaining different source material. A difference with changed "
        "evidence can also arise from variation in answering or grading.",
        table(
            [
                "Study",
                "Change under verified menu",
                "Paired answers",
                "Static support",
                "Verified support",
                "Verified wins",
                "Verified losses",
            ],
            [
                [g, k, v["n"], v["static"], v["verified"], v["wins"], v["losses"]]
                for g, values in counts.items()
                for k, v in values.items()
            ],
        ),
    ]
    (bank.MAIN / "reading-decisions.md").write_text("\n\n".join(body) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", action="store_true")
    freeze() if cli.parse_args().plan else main()
