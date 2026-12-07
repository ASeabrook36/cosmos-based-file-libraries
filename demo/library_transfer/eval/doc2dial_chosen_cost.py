"""Time the four confirmed 300-token library reader configurations and count their local physical index bytes."""

import gzip
import json
import random
from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.eval import doc2dial_cost as cost
from demo.library_transfer.eval import doc2dial_native as trial
from demo.library_transfer.eval import doc2dial_sections as sections
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid


def main():
    d, packets = study.verify_seal(trial.OUT)
    arms = d["arms"]
    repetitions = 4
    rng = random.Random(60726)
    unit_counts = []
    result = []
    for name in ("A", "B"):
        dest = trial.D / name
        docs = {k: (dest / "corpus" / k).read_text() for k in study.read(dest / "files.json")}
        qs = study.read(dest / "gold.json")
        originals = json.loads(gzip.decompress((dest / "openings.json.gz").read_bytes()))
        short = study.read(dest / "short-controls.json")["rows"]
        truth = {
            (z["id"], z["arm"]): z["ranges"] for z in originals + short if z["scope"] == "library" and z["cap"] == 300
        }
        with DenseEncoder("/private/tmp/library-gov-section-transfer.sqlite") as encoder:
            index = sections.Library(docs, encoder)
            base = index.reader
            short_arm = study.read(trial.OUT / "freeze.json")["strongestShortOnAOnly"]
            assert short_arm == "fixed125"
            spans = [s for doc in base.docs.values() for s in doc.windows(doc.root, 125)]
            base.units[short_arm] = spans
            base.indexes[short_arm] = Hybrid([s.doc + "\n" + docs[s.doc][s.lo : s.hi] for s in spans], encoder)
            try:
                for arm in arms:
                    ix = base.indexes[arm]
                    unit_counts.append(
                        dict(
                            panel=name,
                            arm=arm,
                            units=len(base.units[arm]),
                            vectorBytes=ix.vectors.nbytes,
                            lexicalSQLiteBytes=len(ix.db.serialize()),
                        )
                    )
                for rep in range(repetitions):
                    jobs = [(q, a) for q in qs for a in arms]
                    rng.shuffle(jobs)
                    for q, arm in jobs:
                        view, ms = cost.call(index, q["question"], arm, 300, encoder)
                        assert (
                            view["ranges"] == truth[q["id"], arm] and view["tokens"] == packets[q["id"]][arm]["tokens"]
                        )
                        result.append(
                            dict(panel=name, id=q["id"], arm=arm, ms=ms, repetition=rep, tokens=view["tokens"])
                        )
            finally:
                index.close()
    summary = {}
    group = defaultdict(list)
    for r in result:
        group[r["arm"]].append(r)
    for a, v in group.items():
        size = [r for r in unit_counts if r["arm"] == a]
        summary[a] = dict(
            n=len(v),
            tokens=mean(r["tokens"] for r in v),
            p50p95ms=np.quantile([r["ms"] for r in v], [0.5, 0.95]).tolist(),
            units=sum(r["units"] for r in size),
            vectorBytes=sum(r["vectorBytes"] for r in size),
            lexicalSQLiteBytes=sum(r["lexicalSQLiteBytes"] for r in size),
        )
    study.write_once(
        trial.D / "chosen-query-cost.json",
        dict(
            freeze=study.filehash(trial.OUT / "freeze.json"),
            method="Four randomized warm independent retrievals per question and arm, fresh small local "
            "embedding, original corpus-wide hybrid rank/packing, matched original packet every time. "
            "Index sizes give own search index only. Every arm can also use the same 500-window index "
            "to locate a crop if necessary. Existing cache and shared machine; actual native answer time "
            "is scored separately.",
            summary=summary,
            activeIndexSizes=unit_counts,
            rows=result,
        ),
    )
    print(summary, flush=True)


if __name__ == "__main__":
    main()
