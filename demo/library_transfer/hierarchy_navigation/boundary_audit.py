"""Independently inspect source layout at the actual proposed boundaries, without questions or agent outcomes."""

import argparse
import bisect
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import fixture, qualified_trial, reader

ROOT = qualified_trial.OUT
OUT = study.root_for("hierarchy-navigation-layout-audit")
FLAG = {"type": "string", "enum": ["yes", "no", "unclear"]}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["cases"],
    "properties": {
        "cases": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "start", "end", "level", "why"],
                "properties": {
                    "id": {"type": "string"},
                    "start": FLAG,
                    "end": FLAG,
                    "level": FLAG,
                    "why": {"type": "string"},
                },
            },
        }
    },
}
RULES = (
    "You are auditing segmentation of public document text. Inspect only the supplied original text around "
    "a candidate reading unit. The labeled first and last blocks are the proposed unit's actual beginning "
    "and end. Mark start yes if the unit begins at a credible author-intended heading introducing substantive "
    "content, no if it starts with running furniture, a contents listing, table cell, fragment, or ordinary "
    "paragraph. Mark end yes if the next material begins a new unit at the same or higher level, or the source "
    "has ended, and no if substantive continuation is cut off. Mark level yes if the claimed section is a "
    "real local unit, or the claimed chapter groups multiple coherent subordinate units. Choose unclear "
    "where extraction makes the evidence ambiguous. Evaluate each separately. Do not supply missing text. "
    "Return one short concrete explanation per item."
)
ROLES = [
    "Review the original layout conservatively.",
    "Independently inspect the typography and continuity of the original text.",
    "Adjudicate the boundary using the strongest local source evidence.",
]


def samples():
    bank = study.read(ROOT / "option-bank.json")["queries"]
    options = sorted(
        {
            (q["document"], *v["range"], v["sourceKind"])
            for q in bank.values()
            for v in q["arms"]["headings"].values()
            if v["sourceKind"] in ("section", "chapter")
        }
    )
    data = []
    mapping = {}
    for doc, lo, hi, level in options:
        content = (fixture.OUT / "corpus" / doc).read_bytes().decode()
        src = reader.Source(doc, content)
        a = bisect.bisect_right(src.starts, lo) - 1
        b = bisect.bisect_right(src.starts, hi - 1) - 1

        def block(start, end, lines=src.lines):
            text = "\n".join(lines[max(0, start) : min(len(lines), end)])
            return reader.short(text, 160)

        key = study.qc.digest(f"{doc}/{lo}/{hi}/{level}".encode())[:16]
        mapping[key] = [doc, lo, hi, level]
        data.append(
            {
                "id": key,
                "readingUnit": level,
                "beforeStart": block(a - 6, a),
                "start": block(a, min(b + 1, a + 10)),
                "interiorAtOneThird": block(a + (b - a) // 3, a + (b - a) // 3 + 4),
                "interiorAtTwoThirds": block(a + 2 * (b - a) // 3, a + 2 * (b - a) // 3 + 4),
                "end": block(max(a, b - 8), b + 1),
                "afterEnd": block(b + 1, b + 9),
                "endOfFile": not content[hi:].strip(),
            }
        )
    data.sort(key=lambda r: r["id"])
    study.write_once(OUT / "source-only.json", data)
    study.write_once(OUT / "original-ranges.json", mapping)
    study.write_once(
        OUT / "protocol.json",
        {
            "qualifiedPacketFreeze": study.filehash(ROOT / "freeze.json"),
            "code": study.filehash(Path(__file__)),
            "originalOnly": study.filehash(OUT / "source-only.json"),
            "schema": SCHEMA,
            "rules": RULES,
            "roles": ROLES,
            "batchSize": 6,
            "evaluation": "Review every distinct section/chapter option without the question, model "
            "answers, chosen options or benchmark key. Audit outcomes never change the reader.",
        },
    )
    return data


def run(live):
    items = samples()
    votes = {}
    reviews = []
    with study.context(OUT, OUT.name):
        if live:
            study.native.preflight()
        for role in range(3):
            candidates = [
                r
                for r in items
                if role < 2
                or tuple(votes[r["id"]][0][f] for f in ("start", "end", "level"))
                != tuple(votes[r["id"]][1][f] for f in ("start", "end", "level"))
            ]
            if role == 1:
                candidates = list(reversed(candidates))
            for start in range(0, len(candidates), 6):
                batch = candidates[start : start + 6]
                prompt = ROLES[role] + "\n" + RULES + "\n" + study.qc.encode(batch)
                folder = f"layout/{role + 1}-{study.common.idhash([r['id'] for r in batch])[:12]}"
                rec = study.native.session(folder, prompt, SCHEMA, study.JUDGE, live)
                decided = rec["decision"]["cases"]
                assert sorted(x["id"] for x in decided) == sorted(x["id"] for x in batch)
                for z in decided:
                    votes.setdefault(z["id"], []).append(z)
                reviews.append(
                    {
                        "folder": folder,
                        "thread": rec["thread"],
                        "tokens": sum(rec["usage"][k] for k in ("input_tokens", "output_tokens")),
                        "promptTokens": tokens(prompt),
                    }
                )
    result = {k: v[-1] for k, v in votes.items()}
    assert len(result) == len(items) and len({r["thread"] for r in reviews}) == len(reviews)
    totals = {
        "units": len(items),
        "thirdReviewed": sum(len(v) == 3 for v in votes.values()),
        "start": dict(Counter(r["start"] for r in result.values())),
        "end": dict(Counter(r["end"] for r in result.values())),
        "level": dict(Counter(r["level"] for r in result.values())),
        "allThreeYes": sum(all(z[k] == "yes" for k in ("start", "end", "level")) for z in result.values()),
    }
    study.write_once(OUT / "decisions.json", {"summary": totals, "decisions": result, "reviews": reviews})
    print(totals, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live", action="store_true")
    run(cli.parse_args().live)
