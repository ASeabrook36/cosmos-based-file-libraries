"""Seal and replay the reader without loading evaluator keys or answer text."""

import argparse
import gzip
import json
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

from .reader import Library
from .sources import CACHE, HERE, LOCAL, OUT


def freeze():
    files = [HERE / f for f in ("protocol.md", "sources.py", "reader.py", "search.py", "score.py")]
    files += [
        OUT / "selection.json",
        study.TRIAL / "claim_evidence/reader.py",
        study.TRIAL / "reader/engine.py",
        study.TRIAL / "paper_tree/nodes.py",
        study.TRIAL / "reader/dense.py",
    ]
    study.write_once(
        OUT / "reader-lock.json", dict(files={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files})
    )


def run(panel, scope):
    freeze()
    dest, source = OUT / panel, LOCAL / panel
    dest.mkdir(exist_ok=True)
    output = dest / (scope + ".json.gz")
    if output.exists():
        return
    questions = study.read(source / "questions.json")
    sources = {f.stem: study.read(f) for f in sorted((source / "sources").glob("*.json"))}
    with DenseEncoder(CACHE / ("conversation-turns-" + panel + ".sqlite")) as enc:
        groups = [(list(sources), questions)] if scope == "library" else [([q["file"]], [q]) for q in questions]
        rows, stats = [], []
        for docs, batch in groups:
            index = Library([sources[d] for d in docs], enc)
            stats.append(dict(storage=index.storage, startupMS=index.startup))
            try:
                for q in batch:
                    t = perf_counter()
                    v = enc.encode([q["question"]], cache=False)[0]
                    enc_ms = 1000 * (perf_counter() - t)
                    ranks, sup, times = index.prepare(q["question"], v)
                    for cap in (160, 900, 5000):
                        outputs = index.packets(ranks, sup, times, cap)
                        rows.append(
                            dict(id=q["id"], cap=cap, docs=docs, active=bool(sup), queryMS=enc_ms, packets=outputs)
                        )
            finally:
                index.close()
    temp = output.with_suffix(".part")
    temp.write_bytes(gzip.compress(json.dumps(dict(stats=stats, rows=rows), separators=(",", ":")).encode(), mtime=0))
    temp.replace(output)
    print(panel, scope, len(questions), len(rows), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    cli.add_argument("scope", choices=("library", "given"))
    args = cli.parse_args()
    run(args.panel, args.scope)
