"""Separate true internal heading words from an extra copy of the document title, with existing vectors."""

import gzip
import json
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from demo.library_transfer.current_baseline import engine
from demo.library_transfer.current_baseline.format_coverage import adjusted
from demo.library_transfer.current_baseline.physical import load, paths
from demo.library_transfer.current_baseline.sizes import REGISTRY
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEO
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.geometry.join import intervals
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from .build import CACHE, OUT, forms, h
from .shared_source import clusters

MODES = ("keepDocumentTitleCopies", "keepInternalHeadings")
CONTRASTS = (
    ("actual", "keepDocumentTitleCopies"),
    ("actual", "keepInternalHeadings"),
    ("keepInternalHeadings", "fileTitleBody"),
    ("keepDocumentTitleCopies", "fileTitleBody"),
)
SUB = OUT / "title-factor"


class ExistingVectors:
    def __init__(self, v):
        self.v = v

    def encode(self, texts):
        assert len(texts) == len(self.v)
        return self.v


def seal():
    SUB.mkdir(exist_ok=True)
    study.write_once(
        SUB / "lock.json",
        dict(
            originalHeadingSeal=study.filehash(OUT / "lock.json"),
            implementation=study.filehash(Path(__file__)),
            contrasts=[list(x) for x in CONTRASTS],
            rule=(
                "Select the original actual or file/title/body index text and vector for every fixed chunk. "
                "Retain the carried heading either when its casefolded spelling equals the stored document title "
                "or when it differs. Different strings include generic internal labels. Independently classify "
                "target sources by zero, one or two-plus different internal names. Keep the original chunk "
                "rendering, 900-token cap, retrieval method and source-scoring rules."
            ),
        ),
    )
    return study.filehash(SUB / "lock.json")


def packets(label, encoder):
    out = SUB / label
    if (out / "seal.json").is_file():
        return
    location, _, _ = paths(label, 425)
    qs = study.read(location / "queries.json")
    by_scope = defaultdict(dict)
    for uid, q in qs.items():
        by_scope[q["scope"]][uid] = q["query"]
    panel, base_stage = REGISTRY[label]
    src = study.ROOT / study.read(study.root_for(base_stage) / "design.json")["fixture"] / "corpus"
    originals = {
        p.relative_to(src).as_posix(): (study.filehash(p), p.read_text().splitlines()) for p in src.rglob("*.md")
    }
    records = defaultdict(dict)
    doc_heads = defaultdict(set)
    before = encoder.inferred
    for scope, members in by_scope.items():
        base = load(location / scope)
        stored = [v for (v,) in base.hybrid.db.execute("SELECT body FROM item ORDER BY rowid")]
        reps, _ = forms(base.chunks, stored)
        naked = encoder.encode(reps["fileTitleBody"])
        same = []
        for c, row in zip(base.chunks, stored, strict=True):
            file_title = row.split("\n", 1)[0].removeprefix(c.document + " | ")
            is_copy = bool(c.heading and c.heading.casefold() == file_title.casefold())
            same.append(is_copy)
            doc_heads[c.document]
            if c.heading and not is_copy:
                doc_heads[c.document].add(c.heading.casefold())
        for mode in MODES:
            retain = [copy if mode == "keepDocumentTitleCopies" else not copy for copy in same]
            texts = [stored[i] if k else reps["fileTitleBody"][i] for i, k in enumerate(retain)]
            vector_rows = np.where(np.array(retain)[:, None], base.hybrid.vectors, naked)
            ix = engine.NativeIndex.__new__(engine.NativeIndex)
            ix.chunks = base.chunks
            ix.hybrid = Hybrid(texts, ExistingVectors(vector_rows))
            for uid, query in members.items():
                result = ix.packet(query, encoder.encode([query])[0], neighbor=True)
                study.check_sources(result, originals, 900)
                records[uid][mode] = result
            ix.hybrid.db.close()
        base.hybrid.db.close()
    assert encoder.inferred == before, "Factorial should reuse every source and query vector."
    out.mkdir(exist_ok=True)
    b = gzip.compress(json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    (out / "packets.json.gz").write_bytes(b)
    study.write_once(
        out / "seal.json",
        dict(
            panel=panel,
            sha256=h(b),
            newVectorInferences=0,
            sourceInternalHeadings={k: len(v) for k, v in doc_heads.items()},
        ),
    )
    print("Frozen title factor", label, len(records), "questions, zero new embeddings", flush=True)


def score():
    old = {(r["panel"], r["id"]): r for r in study.read(OUT / "source-rows.json")}
    gold = {(r["panel"], r["id"]): r for r in study.read(GEO / "rows.json")}
    ids = clusters()
    result = []
    for label, (panel, _) in REGISTRY.items():
        root = SUB / label
        seal = study.read(root / "seal.json")
        p = root / "packets.json.gz"
        assert study.filehash(p) == seal["sha256"]
        rs = json.loads(gzip.decompress(p.read_bytes()))
        ev = adjusted(ProofCoverage(panel))
        for uid, arms in rs.items():
            vals = {name: ev.score(uid, packet) for name, packet in arms.items()}
            prior = old[panel, uid]["arms"]
            vals.update({arm: prior[arm]["complete"] for arm in ("actual", "fileTitleBody")})
            found = [
                seal["sourceInternalHeadings"][name]
                for name in gold[panel, uid]["clusters"]
                if name in seal["sourceInternalHeadings"]
            ]
            target = (
                "unknown" if not found else ("none" if max(found) == 0 else "one" if max(found) == 1 else "two or more")
            )
            result.append(
                dict(
                    id=uid,
                    panel=panel,
                    cluster=ids[panel, uid],
                    valid=vals["actual"] is not None,
                    sourceInternalHeadings=target,
                    complete=vals,
                )
            )
    study.write_once(SUB / "source-rows.json", result)
    grouped = {"all": result, "standalone": [r for r in result if r["panel"] in ("U1", "U2")]}
    grouped.update({panel: [r for r in result if r["panel"] == panel] for panel, _ in REGISTRY.values()})
    grouped.update(
        {
            "target " + b: [r for r in result if r["sourceInternalHeadings"] == b]
            for b in ("none", "one", "two or more", "unknown")
        }
    )
    summary = []
    for group, allrows in grouped.items():
        valid = [r for r in allrows if r["valid"]]
        if not valid:
            continue
        for a, b in CONTRASTS:
            changes = [dict(cluster=r["cluster"], delta=int(r["complete"][a]) - int(r["complete"][b])) for r in valid]
            summary.append(
                dict(
                    group=group,
                    candidate=a,
                    control=b,
                    n=len(valid),
                    all=len(allrows),
                    candidateYes=sum(r["complete"][a] for r in valid),
                    controlYes=sum(r["complete"][b] for r in valid),
                    wins=sum(r["delta"] == 1 for r in changes),
                    losses=sum(r["delta"] == -1 for r in changes),
                    deltaPP=round(100 * mean(r["delta"] for r in changes), 2),
                    sourceCluster95=intervals(changes),
                )
            )
    study.write_once(SUB / "pairs.json", summary)
    a = [r for r in summary if r["candidate"] == "actual"]
    text = [
        "# Internal heading or duplicated document title?",
        "Both control variants use exact stored bytes and previously computed vectors. The actual minus "
        "keepDocumentTitleCopies contrast isolates the addition of internal headings while preserving every "
        "duplicate document title. Actual minus keepInternalHeadings isolates title repetition. Intervals group "
        "shared original sources across panels.",
        table(
            ["Group", "Actual vs", "Scorable/all", "Source proofs", "Wins", "Losses", "Difference pp", "95% interval"],
            [
                [
                    r["group"],
                    r["control"],
                    f"{r['n']}/{r['all']}",
                    f"{r['candidateYes']} vs {r['controlYes']}",
                    r["wins"],
                    r["losses"],
                    r["deltaPP"],
                    r["sourceCluster95"],
                ]
                for r in a
            ],
        ),
    ]
    (SUB / "readout.md").write_text("\n\n".join(text) + "\n")
    print([r for r in a if r["group"] in ("all", "standalone")])


if __name__ == "__main__":
    seal()
    deadline = time.monotonic() + 7200
    with DenseEncoder(CACHE) as encoder:
        for label in ("primary", "unscoped", "scope-b", "scope-c", "u1", "u2"):
            while not (OUT / label / "seal.json").is_file():
                if time.monotonic() > deadline:
                    raise TimeoutError(label)
                time.sleep(5)
            packets(label, encoder)
    while not (OUT / "source-rows.json").is_file():
        if time.monotonic() > deadline:
            raise TimeoutError("main heading scorer")
        time.sleep(5)
    score()
