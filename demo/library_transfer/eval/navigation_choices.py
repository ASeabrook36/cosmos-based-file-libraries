"""Audit which visible menu entries the model opened, including exact full-versus-bounded section choices."""

import argparse
import re
from collections import Counter, defaultdict
from statistics import mean

import study
from navigation import ITEM

ROW = re.compile(r"^(\S+) \| hit L(\d+) \| open (\d+) tokens \|")
SECTION = re.compile(r"\| section L(\d+)-L(\d+) \((\d+) tokens\):")
LEAD = [
    re.compile(
        r"^\s*(?:(?:the|my)\s+)?(?:(?:correct|best)\s+)?(?:answer|choice|option)\s*(?:is\s*|:\s*)?\(?([A-D])(?:\)|\.|\s|:|$)",
        re.I,
    ),
    re.compile(r"^\s*[\[(]?([A-D])[\]).:\-–—](?:\s|$)", re.I),
    re.compile(r"^\s*([A-D])\s*[-–—\n]", re.I),
]


def menus(text):
    result = {}
    for rank, line in enumerate(text.splitlines(), 1):
        row = ROW.match(line)
        assert row, (rank, line)
        sec = SECTION.search(line)
        result[row[1]] = dict(
            rank=rank, hitLine=int(row[2]), openTokens=int(row[3]), fullSectionTokens=int(sec[3]) if sec else None
        )
    return result


def letter(a):
    text = a.replace("**", "").replace("`", "")
    for p in LEAD:
        m = p.search(text)
        if m:
            return m[1].upper()
    return None


def collect(out):
    d, packets = study.verify_seal(out)
    facts = study.read(study.ROOT / d["fixture"] / "provenance.json")["files"]
    reviews = {(a["id"], a["tier"], a["arm"]): a for a in study.read(out / "reviews.json")["rows"]}
    rows = []
    for a in study.read(out / "answers.json"):
        arm = a["arm"]
        q = packets[a["id"]]
        v = q[arm]
        offered = menus(v["menu"])
        choices = []
        reads = 0
        searches = 0
        for c in a["followups"]:
            if c["tool"] == "search_passages":
                offered.update(menus(c["packet"]["menu"]))
                searches += 1
            else:
                reads += 1
                for idx, actual in zip(c["args"]["ids"], c["packet"]["unitCosts"], strict=True):
                    meta = offered[idx]
                    assert actual == meta["openTokens"]
                    full = meta["fullSectionTokens"]
                    kind = "window" if full is None else ("wholeSection" if full <= ITEM else "boundedSection")
                    choices.append({**meta, "id": idx, "kind": kind})
        given = letter(a["answer"])
        expected = facts[q["document"]]["label"]
        rows.append(
            dict(
                id=a["id"],
                tier=a["tier"],
                genre=q["genre"],
                arm=arm,
                choices=choices,
                readCalls=reads,
                searchCalls=searches,
                initialOpeningTokens=v["openingTokens"],
                initialMenuTokens=v["menuTokens"],
                grounded=reviews[a["id"], a["tier"], arm]["supported"],
                givenLetter=given,
                officialLetter=expected,
                exactLetterCorrect=given == expected if given else None,
            )
        )
    summary = {}
    for arm in d["arms"]:
        items = [r for r in rows if r["arm"] == arm]
        by_genre = defaultdict(Counter)
        for r in items:
            by_genre[r["genre"]]["n"] += 1
            by_genre[r["genre"]]["supported"] += r["grounded"]
        summary[arm] = dict(
            n=len(items),
            supported=sum(r["grounded"] for r in items),
            byGenre=by_genre,
            stoppedAfterOpening=sum(not r["searchCalls"] and not r["readCalls"] for r in items),
            searches=sum(r["searchCalls"] for r in items),
            batchOpens=sum(r["readCalls"] for r in items),
            individualItems=dict(Counter(c["kind"] for r in items for c in r["choices"])),
            openingMeanTokens=mean(r["initialOpeningTokens"] for r in items),
            menuMeanTokens=mean(r["initialMenuTokens"] for r in items),
            unambiguousParsedLetters=sum(r["givenLetter"] is not None for r in items),
            correctAmongParsedLetters=sum(r["exactLetterCorrect"] is True for r in items),
        )
    study.write_once(
        out / "navigation-choices.json",
        dict(
            rows=rows,
            summary=summary,
            note="Conservative leading-answer parser; blind correctness and full support are separate.",
        ),
    )
    print(summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", default="navigation-longbench-a")
    collect(study.root_for(p.parse_args().stage))
