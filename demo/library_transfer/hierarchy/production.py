"""Change only the target in the real the library chunker, then search the exact emitted chunks."""

import argparse
import gzip
import json
from collections import defaultdict
from functools import partial
from pathlib import Path
from statistics import median
from unittest.mock import patch

from demo.library_transfer.current_baseline import engine
from demo.library_transfer.current_baseline.format_coverage import adjusted
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from fli.chunking import Chunker

from . import trial

SETTINGS = [(500, 50), (5000, 50), (5000, 500)]


def run(panel, geometry_only=False):
    root = trial.PANELS[panel] / "corpus"
    out = trial.OUT / panel / "production"
    protocol = study.read(trial.OUT / panel / "protocol.json")
    study.write_once(
        out / "protocol.json",
        dict(
            settings=[list(x) for x in SETTINGS],
            caps=[900, 5500],
            sourceProtocol=study.filehash(trial.OUT / panel / "protocol.json"),
            code=study.filehash(Path(__file__)),
            chunker=study.filehash(study.ROOT / "src/fli/chunking.py"),
            engine=study.filehash(Path(engine.__file__)),
            question="Change target with overlap fixed at 50. Secondary 10% overlap. Original project layout and native text. Same local hybrid search and source budgets.",
        ),
    )
    archive = out / "packets.json.gz"
    widths = {}
    rows = []
    geometries = {}
    with DenseEncoder(Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")) as encoder:
        for target, overlap in SETTINGS:
            key = f"{target}/{overlap}"
            chunks = []
            titles = {}
            for name, digest in protocol["source"].items():
                path = root / name
                assert study.filehash(path) == digest
                with patch.object(engine, "Chunker", partial(Chunker, target=target, overlap=overlap)):
                    title, units, _, _ = engine.locate_chunks(path, root)
                titles[name] = title
                chunks.extend(units)
            widths[key] = [tokens(c.text) for c in chunks]
            geometries[key] = dict(
                chunks=len(chunks),
                medianTokens=median(widths[key]),
                maxTokens=max(widths[key]),
                over900=sum(w > 900 for w in widths[key]),
                over4000=sum(w > 4000 for w in widths[key]),
            )
            if geometry_only or archive.exists():
                continue
            index = engine.NativeIndex(chunks, titles, encoder)
            try:
                for q in protocol["questions"]:
                    vec = encoder.encode([q["question"]])[0]
                    for cap in (900, 5500):
                        for neighbor in (False, True):
                            v = index.packet(q["question"], vec, neighbor, cap)
                            ranges = [
                                [s["document"], s["start_line"], s["start_char"], s["end_char"]] for s in v["sources"]
                            ]
                            rows.append(
                                dict(
                                    id=q["id"],
                                    setting=key,
                                    cap=cap,
                                    neighbor=neighbor,
                                    tokens=v["tokens"],
                                    ranges=ranges,
                                )
                            )
            finally:
                index.hybrid.db.close()
    study.write_once(out / "unit-sizes.json", geometries)
    if geometry_only:
        print(panel, geometries, flush=True)
        return
    if not archive.exists():
        archive.write_bytes(gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0))
    data = json.loads(gzip.decompress(archive.read_bytes()))
    ev = adjusted(ProofCoverage(panel))
    counts = defaultdict(lambda: [0, 0])
    obs = []
    for row in data:
        sources = [
            dict(
                document=doc, start_line=n, end_line=n, start_char=a, end_char=b, text=ev.documents[doc][0][n - 1][a:b]
            )
            for doc, n, a, b in row["ranges"]
        ]
        packet = dict(text="\n".join(s["text"] for s in sources), sources=sources)
        ok = ev.score(row["id"], packet)
        arm = f"{row['setting']}/{row['cap']}/{'nearby' if row['neighbor'] else 'direct'}"
        if ok is not None:
            counts[arm][0] += int(ok)
            counts[arm][1] += 1
        obs.append(dict(id=row["id"], arm=arm, proof=ok, tokens=row["tokens"]))
    study.write_once(out / "source-scores.json", dict(packets=study.filehash(archive), counts=dict(counts), rows=obs))
    print(panel, dict(counts), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=trial.PANELS)
    cli.add_argument("--geometry-only", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.geometry_only)
