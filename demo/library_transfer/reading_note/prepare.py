"""Offer a short generated note only when its complete original support is visible."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.catalogue.bundles import BundleReader, validate
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import terms, tokens
from demo.library_transfer.rerank.packets import flat_groups

HERE = Path(__file__).resolve().parent
LABEL = "Generated reading note. Verify its interpretation against the original excerpts below.\n"
HEADER = "\n\nOriginal excerpts\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "ingest", "questions", "cache", "out"):
        cli.add_argument("--" + n, required=True, type=Path)
    a = cli.parse_args()
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    validate(a.fixture / "corpus", a.ingest)
    qs = study.read(a.questions)
    assert all(set(q) == {"question", "id"} for q in qs)
    records = study.read(a.ingest / "records.json")
    by_card = defaultdict(list)
    for row in records:
        by_card[row["card"]].append(row)
    cards = list(by_card)
    study.write_once(
        out / "policy.json",
        dict(
            implementation=study.filehash(Path(__file__)),
            protocol=study.filehash(HERE / "protocol.md"),
            sourceNotes=study.filehash(a.ingest / "records.json"),
            questions=study.filehash(a.questions),
        ),
    )
    with DenseEncoder(a.cache) as encoder:
        e = Engine(a.fixture / "corpus", encoder)
        b = BundleReader(e, records)
        assert len(b.groups) == len(cards)
        try:
            views = []
            deployment = []
            for q in qs:
                query = q["question"]
                vec = encoder.encode([query], cache=False)[0]
                raw, rank = e._direct(query, vec)
                groups = flat_groups(e, rank[:36], False)
                ordinary = e._pack(groups, 900)
                original, guide, selected = ordinary, ordinary, None
                qt = set(terms(query))
                for i in np.argsort(-b.index.scores(query, vec), kind="stable")[:24]:
                    record = by_card[cards[i]][0]
                    note = " ".join(record["text"].split())
                    if tokens(note) > 132 or len(qt & set(terms(note))) < 2:
                        continue
                    prefix = LABEL + note + HEADER
                    short = e._pack(groups, 900 - tokens(prefix) - 2)
                    keys = {(s["document"], s["start_line"], s["start_char"], s["end_char"]) for s in short["sources"]}
                    required = {k for part in b.groups[i] for k in part}
                    if not required or not all(
                        (z.doc, z.line, z.a, z.b) in keys for k in required if (z := e.atoms[k])
                    ):
                        continue
                    text = prefix + short["text"]
                    if tokens(text) > 900:
                        continue
                    original = short
                    guide = {**short, "text": text, "tokens": tokens(text)}
                    selected = dict(
                        card=str(cards[i]), note=note, requiredOriginalAtoms=len(required), noteTokens=tokens(prefix)
                    )
                    break
                views.append({**q, "arms": {"flat": ordinary, "sameOriginal": original, "withNote": guide}})
                deployment.append(dict(id=q["id"], match=selected))
            study.write_once(out / "views.json", views)
            study.write_once(out / "matches.json", deployment)
            print(out.name, len(views), sum(s["match"] is not None for s in deployment), flush=True)
        finally:
            b.index.db.close()
            e.close()


if __name__ == "__main__":
    main()
