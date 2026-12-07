"""Examine all paired parameter wins/losses using fixed opening rank and the actual cropped final chunk."""

from collections import Counter
from functools import partial
from statistics import mean
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from fli.chunking import Chunker

from . import engine
from .format_coverage import adjusted
from .sizes import OUT, REGISTRY


def run(label):
    panel, base = REGISTRY[label]
    root = OUT / label
    if (root / "mechanism.json").exists():
        return
    design, _ = study.verify_seal(study.root_for(base))
    corpus = study.ROOT / design["fixture"] / "corpus"
    ev = adjusted(ProofCoverage(panel))
    tables = {s: {} for s in (425, 500)}
    for path in sorted(corpus.rglob("*.md")):
        for size in tables:
            with patch.object(engine, "Chunker", partial(Chunker, target=size, overlap=50)):
                _, chunks, _, _ = engine.locate_chunks(path, corpus)
            tables[size].update({(z.document, z.index): z for z in chunks})

    def packet(cards):
        return dict(text="\n\n".join(z[0] for z in cards), sources=[s for item in cards for s in item[1]])

    rows = []
    for q in study.read(root / "packets.json"):
        by_size = {}
        for size in tables:
            evidence = q["arms"][f"v{size}Nearby"]
            card_text = evidence["text"].split("\n\n")
            projected = []
            full = []
            for group, shown in zip(evidence["chunks"], card_text, strict=True):
                c = tables[size][group["document"], group["index"]]
                body = shown.split("\n", 1)[1]
                visible = engine.card(c, len(body))
                assert visible[0] == shown and c.text.startswith(body)
                projected.append(visible)
                full.append(engine.card(c, len(c.text)))
            assert packet(projected) == {k: evidence[k] for k in ("text", "sources")}
            prefixes = [ev.score(q["id"], packet(projected[:k])) for k in range(1, len(projected) + 1)]
            extended = packet(full)
            by_size[size] = dict(
                complete=prefixes[-1],
                firstCompleteChunk=next((i for i, v in enumerate(prefixes, 1) if v), None),
                chunks=len(projected),
                fullChunks=sum(not c["clipped"] for c in evidence["chunks"]),
                clipped=evidence["chunks"][-1]["clipped"],
                completeAtNaturalEndOfLastChunk=ev.score(q["id"], extended),
                additionalTokensToNaturalEnd=engine.tokens(extended["text"]) - evidence["tokens"],
            )
        rows.append(dict(id=q["id"], s425=by_size[425], s500=by_size[500]))
    diff = [z for z in rows if z["s425"]["complete"] is True and z["s500"]["complete"] is False]
    losses = [z for z in rows if z["s425"]["complete"] is False and z["s500"]["complete"] is True]
    summary = dict(
        wins=len(diff),
        losses=len(losses),
        v500RescuedByRestOfSelectedChunk=sum(z["s500"]["completeAtNaturalEndOfLastChunk"] for z in diff),
        v425RescuedByRestOfSelectedChunk=sum(z["s425"]["completeAtNaturalEndOfLastChunk"] for z in losses),
        firstComplete425OnWins=Counter(str(z["s425"]["firstCompleteChunk"]) for z in diff),
        meanFullChunks500=mean(z["s500"]["fullChunks"] for z in rows),
        meanFullChunks425=mean(z["s425"]["fullChunks"] for z in rows),
    )
    study.write_once(root / "mechanism.json", dict(panel=panel, summary=summary, rows=rows))
    print(panel, summary, flush=True)


if __name__ == "__main__":
    for tag in REGISTRY:
        run(tag)
