"""Build four source-reopenable first responses to the same unscoped question."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Source
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.published_pdf import prepare as pdf
from demo.library_transfer.published_pdf.search import Hit, pack
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from . import prepare, text_rank


def build(universe):
    root = prepare.OUT
    dest = root / "rankings" / universe
    pages, questions, texts = text_rank.inputs(universe)
    reserved = study.read(root / "native-reserve.json")
    wanted = {r["id"] for r in reserved["rows"]}
    ranks = load(dest / "visual.json.gz")
    source_ranks = load(dest / "text.json.gz")
    assert ranks["ids"] == source_ranks["ids"] == [p["id"] for p in pages]
    bodies = [texts[p["id"]] for p in pages]
    spans, units = [], []
    groups = defaultdict(list)
    by_file = defaultdict(list)
    for i, p in enumerate(pages):
        by_file[p["file"]].append(i)
        text = bodies[i]
        skip = text.index("\n") + 1 if p["collection"] == "scan" and text.startswith("# ") else 0
        body = text[skip:]
        if body.strip():
            src = Source(p["id"], body)
            for span in src.windows(src.root, 500):
                groups[p["file"]].append(len(spans))
                spans.append(Hit(i, skip + span.lo, skip + span.hi))
                units.append(body[span.lo:span.hi])
    for doc, indices in by_file.items():
        if not groups[doc]:
            for i in indices:
                groups[doc].append(len(spans))
                spans.append(Hit(i, 0, 0))
                units.append("")
    adjacent = {}
    for group in groups.values():
        for j, ix in enumerate(group):
            adjacent[ix] = group[max(0, j-1):j] + group[j+1:j+2]
    rows = []
    with DenseEncoder(pdf.DATA / f"visual-search-text-{universe}.sqlite") as enc:
        flat = Hybrid(units, enc)
        try:
            for q in questions:
                key = q["id"]
                if key not in wanted:
                    continue
                v = enc.encode([q["question"]], cache=False)[0]
                scores = flat.scores(q["question"], v)
                order = np.argsort(-scores, kind="stable").tolist()
                spans35 = [[spans[j].page, spans[j].lo, spans[j].hi] for j in order[:35]]
                assert spans35 == source_ranks["results"][key]["bestSpans"]
                passages = [spans[i] for i in order]
                near = []
                for i in order:
                    near.append(spans[i])
                    if adjacent[i]:
                        near.append(spans[max(adjacent[i], key=lambda j: scores[j])])
                common = pack(bodies, passages, 900)
                views = dict(flat1900=pack(bodies, passages, 1900), near1900=pack(bodies, near, 1900))
                for arm, ranking in (("ocrSelectedPageWith900", "passage"), ("visualSelectedPageWith900", "maxsimHybrid")):
                    idx = ranks["rankings"]["library"][key][ranking][0]
                    page = pages[idx]
                    assert study.filehash(Path(page["image"])) == page["imageSHA256"]
                    views[arm] = dict(common, image=page["image"], sha=page["imageSHA256"], attachedPage=idx+1)
                assert tuple(views) == tuple(reserved["confirmatoryReaders"])
                rows.append(dict(id=key, question=q["question"], views=views))
        finally:
            flat.db.close()
    assert len(rows) == len(wanted.intersection(q["id"] for q in questions))
    store(dest / "native-packets.json.gz", rows)
    study.write_once(dest / "native-packets-lock.json", dict(
        code=study.filehash(Path(__file__)), source=study.filehash(dest / "text.json.gz"),
        ranks=study.filehash(dest / "visual.json.gz"), reserve=study.filehash(root / "native-reserve.json"),
        packets=study.filehash(dest / "native-packets.json.gz"),
        handles="pN addresses position N (one-based) in the frozen page list. File identities and correct positions are hidden.",
    ))
    print(universe, len(rows), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("universe", choices=text_rank.UNIVERSES)
    build(cli.parse_args().universe)
