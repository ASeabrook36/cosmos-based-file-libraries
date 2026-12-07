"""Check explicit, single-blank quotation questions against the answer and the named cited source."""

import argparse
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study

from . import interactive, offline

QUESTION = re.compile(r'^While reviewing (.+?), what exact value completes this statement:\s*[“"](.+?)[”"]\??$', re.S)
ROOT = study.RECORDS / "workspace-quote-answers"


def normal(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).split())


def check(card):
    match = QUESTION.fullmatch(normal(card["question"]))
    ref = card["reference"]
    if not match or not isinstance(ref, (str, int, float)) or isinstance(ref, bool):
        return None
    filename, quote = match.groups()
    blanks = re.split(r"_{3,}", quote)
    target = normal(ref)
    if len(blanks) != 2 or not target or not any(p.strip() for p in blanks):
        return None
    statement = normal(target.join(blanks))
    answer = normal(card["candidate"])
    answer = re.sub(r"\s*(?:\(cited excerpt\)\s*)+$", "", answer).strip()
    exact = answer in {target, target + ".", statement, statement.removesuffix(".")}
    filename = filename.strip("`")
    same_source = []
    for excerpt in card["citedExcerpts"]:
        title, _, content = excerpt.partition("\n")
        expected = title if "/" in filename else Path(title).name
        if expected == filename:
            same_source.append(normal(content))
    # Avoid credit for a suffix such as "1. Action..." inside "11. Action...".
    phrase = re.compile(r"(?<!\w)" + re.escape(statement) + r"(?!\w)")
    confirmed = any(phrase.search(body) for body in same_source)
    repeats_blank = answer.rstrip(".") == normal("".join(blanks)).strip(". ").rstrip(".")
    return dict(
        filename=filename,
        promptQuote=quote,
        value=target,
        completed=statement,
        exactAnswer=exact,
        completeQuoteInNamedCitation=confirmed,
        repeatsQuestionTextWithoutFilling=repeats_blank and not exact,
    )


def run(stage, wait=False):
    out = ROOT / stage
    study.write_once(
        out / "protocol.json",
        dict(
            code=study.filehash(Path(__file__)),
            motivation="Historical model judge credited omitted blank value.",
            scope="Exact named-source quotation completion template. Inspect all selected questions and every arm. "
            "Require the whole answer to equal the original value or completed statement and one valid citation "
            "to contain that completed statement in the named file. Paraphrases and split citations can be missed. "
            "This is a conservative positive check, not a complete grade of all other answers.",
        ),
    )
    sources = {
        "static": (offline.OUT / stage / "evaluator", "all-scored.json", "all-cards.json"),
        "interactive": (interactive.RESULT / stage / "evaluator", "scored.json", "cards.json"),
    }
    for root, scored, _ in sources.values():
        while not (root / scored).is_file():
            if not wait:
                return
            time.sleep(20)
    results = []
    fingerprints = {}
    groups = {}
    for mode, (root, scored, cards_file) in sources.items():
        cards = study.read(root / cards_file)
        fingerprints[mode] = [study.filehash(root / f) for f in (scored, cards_file)]
        for r in study.read(root / scored):
            group = groups.setdefault(mode + "/" + r["arm"], Counter())
            group["allAnswers"] += 1
            proof = check(cards[r["card"]])
            if proof is None:
                continue
            if mode == "static":
                admissible = r["answered"] and r["cited"] and r["allIDsCited"] is True
            else:
                admissible = r["asserted"] and r["valid"] and r["allFiles"]
            certified = bool(proof["exactAnswer"] and proof["completeQuoteInNamedCitation"] and admissible)
            group.update(
                eligible=1,
                judgeFull=int(r["supported"]),
                independentlyConfirmed=int(certified),
                confirmedOnly=int(certified and not r["supported"]),
                judgeOnly=int(r["supported"] and not certified),
            )
            results.append(
                dict(
                    id=r["id"],
                    tier=r["tier"],
                    panel=r["panel"],
                    arm=r["arm"],
                    mode=mode,
                    card=r["card"],
                    evidence=proof,
                    admissible=bool(admissible),
                    confirmed=certified,
                    judgeFull=r["supported"],
                )
            )
    study.write_once(
        out / "results.json",
        dict(protocol=study.filehash(out / "protocol.json"), inputHashes=fingerprints, groups=groups, rows=results),
    )
    print({name: dict(group) for name, group in groups.items()}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["pilot", "strict"])
    cli.add_argument("--wait", action="store_true")
    args = cli.parse_args()
    run(args.stage, args.wait)
