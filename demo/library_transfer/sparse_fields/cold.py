"""Measure actual cold document encoding on a source-hash sample, independent of questions and outcomes."""

import hashlib
import tempfile
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.sparse_intake import trial

from .field import MODEL, OUT, PANELS, Sources, paths


def run():
    samples = []
    for panel in ("U1", "U2"):
        source = Sources(study.RECORDS / PANELS[panel] / "corpus")
        plain, concat = trial.inputs(source)
        path, _, _ = paths(source)
        for name, texts in (("plain", plain), ("concat", concat), ("paths", path)):
            texts = set(texts) - {""}
            chosen = sorted(texts, key=lambda s: hashlib.sha256(("source-only-cold-sparse/v1/" + s).encode()).digest())[
                :16
            ]
            lock = dict(
                panel=panel,
                field=name,
                totalUnique=len(texts),
                inputHashes=[study.qc.digest(s.encode()) for s in chosen],
            )
            with tempfile.TemporaryDirectory() as d:
                worker = trial.Worker(MODEL, Path(d) / "empty.sqlite")
                try:
                    t = perf_counter()
                    worker.run("query", ["initialize local encoder"])
                    load_s = perf_counter() - t
                    times = []
                    for s in chosen:
                        t = perf_counter()
                        row = worker.run("document", [s])[0]
                        times.append(perf_counter() - t)
                        assert row[0]
                finally:
                    worker.close()
            samples.append(
                dict(
                    **lock,
                    oneTimeLoadSeconds=load_s,
                    actualFreshEncodeSeconds=times,
                    medianSeconds=median(times),
                    estimatedColdSeconds=mean(times) * len(texts),
                )
            )
            print(panel, name, "cold sample", round(sum(times), 2), flush=True)
    file = OUT / "sampled-cold-build.json"
    if not file.exists():
        study.qc.save(file, samples)


if __name__ == "__main__":
    run()
