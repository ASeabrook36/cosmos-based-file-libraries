"""Prepare shuffled, source-only pronoun audit cards apart from any question or answer."""

import argparse
import re

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships.selection_common import title

from . import prepare

RUBRIC = (
    "Read the original context. Decide whether the bracketed pronoun refers to the proposed expression. "
    "yes requires the same specific entity. no means another entity is established. uncertain means the source "
    "does not resolve it or the expression only partially identifies it. Record id, decision, and a short reason. "
    "All proposals deserve independent scrutiny. The form has no model confidence, reader name, search question, "
    "answer, answer grade, or retrieval rank."
)


def run(family):
    cards, keys, no_links = [], {}, []
    for side in "AB":
        folder = prepare.OUT / side
        docs = study.read(folder / "documents.json")
        candidates = sorted(
            (d for d, r in docs.items() if d == prepare.order(family + title(r["title"]))[:18]),
            key=lambda d: prepare.order("review-file" + d),
        )
        assert len(candidates) == 24
        used = 0
        for d in candidates:
            source = study.read(folder / "inferred" / (d + ".json"))
            edges = source["edges"]
            if not edges:
                no_links.append(d)
                continue
            body = docs[d]["text"]
            ss = source["sentences"]
            edge = min(edges, key=lambda e: prepare.order("review-link" + d + str(e["mention"])))
            lo, hi = edge["mention"]
            first = ss[max(0, edge["source"] - 4)][0]
            last = ss[edge["source"]][1]
            excerpt = body[first:lo] + "【" + body[lo:hi] + "】" + body[hi:last]
            a, b = edge["name"]
            choices = [("inferred", a, b)]
            other = next(
                (
                    m
                    for m in reversed(list(re.finditer(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)*", body[first:lo])))
                    if not (first + m.start() < b and first + m.end() > a)
                    and m[0].lower()
                    not in (
                        "he",
                        "she",
                        "they",
                        "the",
                        "this",
                        "that",
                        "his",
                        "her",
                        "later",
                        "at",
                        "when",
                        "on",
                        "after",
                        "their",
                        "there",
                        "while",
                        "during",
                        "then",
                        "in",
                    )
                    and m[0].casefold() not in body[a:b].casefold()
                    and body[a:b].casefold() not in m[0].casefold()
                ),
                None,
            )
            if other:
                choices.append(("alternative", first + other.start(), first + other.end()))
            for kind, x, y in choices:
                ident = prepare.order("anonymous" + d + str(lo) + str(x) + str(y))[:16]
                cards.append(dict(id=ident, context=excerpt, expression=body[x:y]))
                keys[ident] = dict(
                    panel=side, document=d, kind=kind, source=source["source"], mention=[lo, hi], proposed=[x, y]
                )
            used += 1
            if used == 6:
                break
    dest = prepare.OUT / "mention-audit"
    study.write_once(dest / f"{family}-blind.json", dict(rubric=RUBRIC, cards=sorted(cards, key=lambda r: r["id"])))
    study.write_once(dest / f"{family}-key.json", dict(rows=keys, withoutAnyLinkBeforeSamplingStopped=no_links))
    print(family, len(cards), "blind cards", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("family", choices=["quoref", "squad"])
    run(p.parse_args().family)
