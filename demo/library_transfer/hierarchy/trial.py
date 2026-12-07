"""Freeze mixed-library hierarchy packets separately from source-proof scoring."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.geometry.representation_checks import boundary_packet
from demo.library_transfer.geometry.short_proof import fixtures
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from . import reader

OUT = study.RECORDS / "hierarchy"
PANELS = {
    "Primary": study.TRIAL / "fixture",
    **{k: v for k, v in fixtures().items() if k in ("U1", "U2", "Authored-unscoped")},
}


def lock(panel):
    folder = PANELS[panel]
    original = {
        p.relative_to(folder / "corpus").as_posix(): p
        for p in sorted((folder / "corpus").rglob("*"))
        if p.suffix in (".md", ".txt")
    }
    docs = {k: p.read_text() for k, p in original.items()}
    questions = [{k: q[k] for k in ("id", "question", "genre", "kind")} for q in study.read(folder / "gold.json")]
    study.write_once(
        OUT / panel / "protocol.json",
        dict(
            source={k: study.filehash(p) for k, p in original.items()},
            questions=questions,
            plan=study.filehash(Path(__file__).with_name("protocol.md")),
            implementation={p.name: study.filehash(p) for p in (Path(__file__), Path(reader.__file__))},
            caps=list(reader.CAPS),
            arms=list(reader.ARMS),
        ),
    )
    return docs, questions


def freeze(panel, cache):
    docs, questions = lock(panel)
    dest = OUT / panel / "packets.json.gz"
    if dest.exists():
        return
    with DenseEncoder(cache) as encoder:
        lib = reader.Library(docs, encoder)
        try:
            rows = {}
            for q in questions:
                start = perf_counter()
                vector = encoder.encode([q["question"]], cache=False)[0]
                embed_ms = 1000 * (perf_counter() - start)
                rows[q["id"]] = {
                    f"{arm}/{cap}": {**view, "embedMs": embed_ms}
                    for (arm, cap), view in lib.query(q["question"], vector).items()
                }
            file_stats = {
                name: dict(
                    sourceTokens=tokens(doc.text),
                    parentCount=len(set(parent for parents in doc.parents.values() for parent in parents)),
                    sections=len(doc.sections),
                    maxDepth=max(len(x) for x in doc.stack.values()),
                )
                for name, doc in lib.docs.items()
            }
            data = dict(
                protocol=study.filehash(OUT / panel / "protocol.json"), vectors=lib.stats, files=file_stats, rows=rows
            )
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
            temp.replace(dest)
        finally:
            lib.close()
    print(panel, "sealed", len(questions), "questions", flush=True)


def evaluate(panel):
    dest = OUT / panel / "packets.json.gz"
    saved = json.loads(gzip.decompress(dest.read_bytes()))
    assert saved["protocol"] == study.filehash(OUT / panel / "protocol.json")
    ev = ProofCoverage(panel)
    names = sorted(ev.texts)
    index = {d: i for i, d in enumerate(names)}
    queries = {q["id"]: q for q in study.read(OUT / panel / "protocol.json")["questions"]}
    metadata = {q["id"]: q for q in study.read(study.RECORDS / "evidence-geometry/rows.json") if q["panel"] == panel}
    observations = []
    for q, arms in saved["rows"].items():
        for arm_cap, item in arms.items():
            converted = [[index[doc], a, b] for doc, a, b in item["ranges"]]
            packet = boundary_packet(ev, names, converted)
            supported = ev.score(q, packet)
            proof_docs = {d for alternative in ev.proofs.get(q, []) for d, _, _ in alternative}
            rr = item["ranges"]
            observations.append(
                dict(
                    id=q,
                    armCap=arm_cap,
                    proof=supported,
                    genre=queries[q]["genre"],
                    spread=metadata[q]["geometry"],
                    anyProofFileOver5000=any(saved["files"][d]["sourceTokens"] > 5000 for d in proof_docs),
                    anyProofFileNested=any(saved["files"][d]["maxDepth"] >= 3 for d in proof_docs),
                    tokens=item["tokens"],
                    queryMs=item["queryMs"] + item["embedMs"],
                    choices=item["choices"],
                    firstFile=rr[0][0] if rr else None,
                )
            )
    groups = defaultdict(list)
    for row in observations:
        groups[row["armCap"]].append(row)
    result = {
        k: dict(
            questions=len(v),
            scorable=sum(z["proof"] is not None for z in v),
            complete=sum(z["proof"] is True for z in v),
            medianTokens=median(z["tokens"] for z in v),
            medianRetrievalMs=median(z["queryMs"] for z in v),
            opens=dict(Counter(action for z in v for action in z["choices"])),
        )
        for k, v in groups.items()
    }
    study.write_once(
        OUT / panel / "source-scores.json", dict(packetSHA256=study.filehash(dest), results=result, rows=observations)
    )
    print(panel, {k: v["complete"] for k, v in result.items()}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "evaluate"))
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("--cache", type=Path)
    args = cli.parse_args()
    if args.action == "freeze":
        freeze(args.panel, args.cache)
    else:
        evaluate(args.panel)
