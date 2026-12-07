"""Build and persist each real guidance index cold, and measure document embeddings, lexical bytes and coordinates."""

import json
import random
import tempfile
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import doc2dial_neighbors as study_arm
from demo.library_transfer.eval import doc2dial_sections as source
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

ARMS = ("fixed500", "fixed125", "fixed190", "artificial", "wholeSection")


def main():
    out = study.root_for("doc2dial-neighbor-transfer")
    out.mkdir(parents=True, exist_ok=True)
    if (out / "ingestion-cost.json").is_file():
        return
    rows = []
    rng = random.Random(6172026)
    for name, data in study_arm.SOURCES.items():
        for panel in "AB":
            here = data / panel
            meta = study.read(here / "files.json")
            raw = {k: (here / "corpus" / k).read_text() for k in meta}
            arms = list(ARMS)
            rng.shuffle(arms)
            for label in arms:
                t0 = perf_counter()
                docs = {k: reader.Source(k, v) for k, v in raw.items()}
                spans = []
                for k, d in docs.items():
                    if label.startswith("fixed"):
                        spans.extend(d.windows(d.root, int(label[5:])))
                    else:
                        heads = [s for s in d.sections if d.text[s.lo : s.hi].strip()]
                        heads[0] = reader.Span(k, 0, heads[0].hi)
                        spans.extend(heads if label == "wholeSection" else source.cuts(d, heads))
                indexed = [s.doc + "\n" + raw[s.doc][s.lo : s.hi] for s in spans]
                t1 = perf_counter()
                with tempfile.TemporaryDirectory(prefix="doc2dial-physical-index-") as tmp, DenseEncoder() as enc:
                    d = Path(tmp)
                    t2 = perf_counter()
                    ix = Hybrid(indexed, enc)
                    t3 = perf_counter()
                    try:
                        np.save(d / "vectors.npy", ix.vectors, allow_pickle=False)
                        (d / "lexical.sqlite").write_bytes(ix.db.serialize())
                        with (d / "coordinates.jsonl").open("w") as f:
                            for s in spans:
                                f.write(json.dumps([s.doc, s.lo, s.hi], separators=(",", ":")) + "\n")
                        t4 = perf_counter()
                        bytes_ = {f.name: f.stat().st_size for f in d.iterdir()}
                        assert enc.warm_hits == 0 and enc.inferred == len(set(indexed))
                        rows.append(
                            dict(
                                panel=panel,
                                study=name,
                                arm=label,
                                documents=len(docs),
                                units=len(spans),
                                originalBytes=sum(len(v.encode()) for v in raw.values()),
                                sourceProjectionSeconds=t1 - t0,
                                encoderStartupSeconds=t2 - t1,
                                indexBuildSeconds=t3 - t2,
                                freshInferenceSeconds=enc.elapsed,
                                persistSeconds=t4 - t3,
                                totalSeconds=t4 - t0,
                                freshlyEmbeddedUniqueUnits=enc.inferred,
                                persistedBytes=bytes_,
                                totalIndexBytes=sum(bytes_.values()),
                            )
                        )
                    finally:
                        ix.db.close()
                print(name, panel, label, len(spans), flush=True)
    groups = defaultdict(list)
    for v in rows:
        for k in (v["study"], "pooled"):
            groups[k, v["arm"]].append(v)
    summary = []
    for (group, arm), vs in sorted(groups.items()):
        keys = (
            "documents",
            "units",
            "originalBytes",
            "sourceProjectionSeconds",
            "encoderStartupSeconds",
            "indexBuildSeconds",
            "freshInferenceSeconds",
            "persistSeconds",
            "totalSeconds",
            "totalIndexBytes",
        )
        summary.append(dict(study=group, arm=arm, **{k: sum(v[k] for v in vs) for k in keys}))
    study.write_once(
        out / "ingestion-cost.json",
        dict(
            note="Cold CPU ingestion in a new encoder process and empty in-memory embedding cache for each independent "
            "index. Exact persisted bytes include normalized vectors in NPY, FTS5 SQLite and original range endpoints. "
            "The shared source bytes are counted separately. Physical neighbors require no extra vectors or edges. "
            "The frozen query-located crop can also use the fixed500 index; add its bytes to a standalone comparator "
            "if it is not already shared. Randomized order, single cold build per arm/panel, shared host. Local costs "
            "do not estimate hosted Azure pricing. Encoder startup is reported separately.",
            rows=rows,
            summary=summary,
        ),
    )
    print("cold ingestion complete", len(rows), flush=True)


if __name__ == "__main__":
    main()
