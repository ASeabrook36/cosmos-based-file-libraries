"""Match the model's own file and line citations to the published evidence coordinates it actually received."""

import argparse
import re
from collections import Counter, defaultdict

import study

from demo.library_transfer.analysis import packet_result

LOCATION = re.compile(r"(?P<doc>[\w./-]+\.md)\s*:\s*L\s*(?P<low>\d+)(?:\s*[-–—]\s*L?\s*(?P<high>\d+))?", re.I)


def extract(answer, visible, lines):
    spans = set()
    unusable = []
    by_file = defaultdict(list)
    for row in visible:
        assert row["start_line"] == row["end_line"]
        by_file[row["document"]].append(row)
    for m in LOCATION.finditer(answer):
        doc = m.group("doc").removeprefix("./")
        lo = int(m.group("low"))
        hi = int(m.group("high") or lo)
        in_bounds = doc in lines and 0 < lo <= hi <= len(lines[doc])
        if in_bounds and any(lo <= s["start_line"] <= hi for s in by_file[doc]):
            spans.add((doc, lo, hi))
        else:
            unusable.append(m.group())
    selected = [s for s in visible if any(s["document"] == d and lo <= s["start_line"] <= hi for d, lo, hi in spans)]
    return selected, sorted(spans), unusable


def run(stage):
    out = study.root_for(stage)
    d, qs = study.verify_seal(out)
    fixture = study.ROOT / d["fixture"]
    corpus = fixture / "corpus"
    lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    rows = []
    totals = defaultdict(Counter)
    for answer in study.read(out / "answers.json"):
        arm, qid = answer["arm"], answer["id"]
        opening = qs[qid][arm]
        seen = opening["sources"] + [s for call in answer["followups"] for s in call["packet"]["sources"]]
        cited, ranges, miss = extract(answer["answer"], seen, lines)
        known = packet_result(gold[qid], opening, lines).get("wholeWitnessesExposed")
        final = packet_result(gold[qid], {"sources": seen}, lines).get("wholeWitnessesExposed")
        named = packet_result(gold[qid], {"sources": cited}, lines).get("wholeWitnessesExposed")
        assert named is None or not named or final
        counts = totals[arm]
        counts["answers"] += 1
        counts["answersWithVisibleLocationCited"] += bool(ranges)
        counts["answersWithAtLeastOneUnusableLocation"] += bool(miss)
        if known is not None:
            counts["coordinateLabeled"] += 1
            counts["openingComplete"] += known
            counts["afterCallsComplete"] += final
            counts["answerCitedComplete"] += named
        rows.append(
            dict(
                id=qid,
                tier=answer["tier"],
                arm=arm,
                opened=known,
                returned=final,
                cited=named,
                visibleCitations=ranges,
                unusableCitations=miss,
            )
        )
    # Convert tuples to lists for idempotent replay of the JSON artifact.
    for r in rows:
        r["visibleCitations"] = [list(v) for v in r["visibleCitations"]]
    study.write_once(
        out / "cited-witnesses.json",
        dict(
            freezeSHA256=study.filehash(out / "freeze.json"),
            answersSHA256=study.filehash(out / "answers.json"),
            method=(
                "Extract explicit file:Lx-Ly locations. Intersect them with the exact source slices "
                "delivered to the agent. Check complete published source witnesses; an alternative correct "
                "citation can miss the publisher's chosen line. Coordinates alone do not establish that "
                "the answer text is correct or qualifies its claim."
            ),
            byArm=totals,
            rows=rows,
        ),
    )
    print(stage, {k: dict(v) for k, v in totals.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True)
    run(parser.parse_args().stage)
