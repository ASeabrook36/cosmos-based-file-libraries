"""Rank original numbered blocks and four ordinary controls under identical source-token limits."""

import argparse
import gzip
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree import nodes, pack
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import outline, select

CAPS = (450, 900, 1200)
ARMS = ("flat125", "near125", "flat425", "near425", "numbered", "shifted", "shiftedLines")


def freeze():
    select.freeze()
    files = [select.HERE / name for name in ("protocol.md", "select.py", "outline.py", "search.py", "score.py")]
    files += [Path(p).resolve() for p in (nodes.__file__, pack.__file__)]
    files += [select.OUT / "sources-lock.json", study.TRIAL / "reader" / "engine.py"]
    study.write_once(
        select.OUT / "design.json",
        dict(
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
            arms=list(ARMS),
            caps=list(CAPS),
            primaryCap=900,
        ),
    )


def neighbor_order(ranks, scores):
    result = []
    seen = set()
    for i in ranks:
        adjacent = [j for j in (i - 1, i + 1) if 0 <= j < len(scores)]
        group = [i]
        if adjacent:
            group.append(max(adjacent, key=lambda j: scores[j]))
        for a in group:
            if a not in seen:
                seen.add(a)
                result.append(a)
    return result


def search_file(file, questions, encoder):
    path = select.OUT / "corpus" / file["document"]
    assert study.filehash(path) == file["sourceSHA256"]
    src = nodes.Source(path.read_bytes().decode())
    true, shifted, aligned = outline.detect(src.text)
    units = {"flat125": src.windows(125, 12), "flat425": src.windows(425, 42)}
    if true:
        units.update(numbered=true, shifted=shifted, shiftedLines=aligned)
    indexes = {}
    stats = {}
    for key, spans in units.items():
        started = perf_counter()
        ix = Hybrid([src.text[n.lo : n.hi] for n in spans], encoder)
        indexes[key] = ix
        stats[key] = dict(
            units=len(spans),
            vectorBytes=ix.vectors.nbytes,
            lexicalBytes=len(ix.db.serialize()),
            buildMs=round((perf_counter() - started) * 1000, 3),
        )
    out = []
    try:
        for hi, (qid, question) in enumerate(questions.items()):
            start = perf_counter()
            vec = encoder.encode([question], cache=False)[0]
            vec_ms = 1000 * (perf_counter() - start)
            rank = {}
            times = {}
            scores = {}
            for k, ix in indexes.items():
                start = perf_counter()
                scores[k] = ix.scores(question, vec)
                rank[k] = np.argsort(-scores[k], kind="stable").tolist()
                times[k] = 1000 * (perf_counter() - start)
            for near, flat in (("near125", "flat125"), ("near425", "flat425")):
                rank[near] = neighbor_order(rank[flat], scores[flat])
            helpers = [units["flat125"][j] for j in rank["flat125"]]
            row = dict(hypothesis=qid, embeddingMs=round(vec_ms, 3), views={})
            order = ARMS[hi % len(ARMS) :] + ARMS[: hi % len(ARMS)]
            for cap in CAPS:
                for arm in order:
                    key = arm.replace("near", "flat") if arm.startswith("near") else arm
                    if key not in units:
                        key = "flat125"
                    rank_key = arm if arm in rank else key
                    start = perf_counter()
                    p = pack.direct(src, file["document"], cap, units[key], rank[rank_key], helpers, False)
                    ms = 1000 * (perf_counter() - start) + vec_ms + sum(times[k] for k in {"flat125", key})
                    text = "\n\n".join(p.parts)
                    assert tokens(text) == p.used <= cap
                    row["views"][arm + "/" + str(cap)] = dict(
                        tokens=p.used, ranges=p.spans, sha256=study.qc.digest(text.encode()), ms=round(ms, 3)
                    )
                if not true:
                    for a in ARMS[-3:]:
                        assert (
                            row["views"][a + "/" + str(cap)]["sha256"] == row["views"]["flat125/" + str(cap)]["sha256"]
                        )
            out.append(row)
    finally:
        for ix in indexes.values():
            ix.db.close()
    return dict(
        source=file["sourceSHA256"],
        chars=len(src.text),
        wordCount=len(src.text.split()),
        outlineRanges=[[v.lo, v.hi] for v in true],
        lineShiftEqualsReal=bool(true) and aligned == true,
        storage=stats,
        rows=out,
    )


def run(panel):
    freeze()
    data = study.read(select.OUT / "selection.json")
    target = select.OUT / panel / "receipts"
    target.mkdir(parents=True, exist_ok=True)
    with DenseEncoder("/private/tmp/fli-original-numbered-prose.sqlite") as encoder:
        for i, f in enumerate(d for d in data["documents"] if d["panel"] == panel):
            path = target / (f["document"] + ".json.gz")
            if not path.exists():
                item = search_file(f, data["questions"], encoder)
                temp = path.with_suffix(".tmp")
                temp.write_bytes(
                    gzip.compress(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
                )
                temp.replace(path)
            if (i + 1) % 8 == 0:
                print(panel, i + 1, "files", flush=True)
    study.write_once(
        select.OUT / panel / "receipts-lock.json",
        dict(
            design=study.filehash(select.OUT / "design.json"),
            files={p.name: study.filehash(p) for p in sorted(target.glob("*.json.gz"))},
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    run(cli.parse_args().panel)
