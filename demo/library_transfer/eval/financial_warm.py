"""Measure warm known-table lookups for the frozen native source packets and the ingestion-time size gate."""

import json
import os
import random
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import native_financial_report as report
import numeric_table_opportunity as numeric
import study
from typed_table_reader import Table
from warm import summarize

from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine


def run():
    out = report.OUT
    if (out / "warm-table-timings.json").exists():
        raise FileExistsError(out / "warm-table-timings.json")
    d, qs = study.verify_seal(out)
    plans = report.register()
    fx = study.ROOT / d["fixture"]
    raw_data = Path("/private/tmp/library-public-bench/tatqa.json")
    assert study.filehash(raw_data) == numeric.SOURCE_SHA
    tables = {s["table"]["uid"]: s["table"]["table"] for s in json.loads(raw_data.read_bytes())}
    rng = random.Random(study.STUDY_SEED)
    cases = study.read(fx / "sample.json")["rows"]
    rng.shuffle(cases)
    samples = []
    before = os.getloadavg()
    with (
        tempfile.TemporaryDirectory(prefix="library-financial-warm-") as temp,
        DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc,
    ):
        for c in cases:
            case = c["id"]
            q = qs[case]
            small = plans[case]["fitsOpening"]
            folder = Path(temp) / case
            folder.mkdir()
            name = c["document"]
            (folder / name).write_bytes((fx / "corpus" / name).read_bytes())
            engine = Engine(folder, enc)
            raw = RawReader(engine)
            t = Table(tables[c["upstream"]], name, enc)
            full = q["table_first900"]["text"]
            configs = list(q.keys() & {"table_first160", "ranked_rows160", "table_first900"}) + ["table_or_rows160"]
            # Freeze a deterministic initial order before random rotations.
            configs.sort()
            try:
                for rep in range(7):
                    rng.shuffle(configs)
                    for arm in configs:
                        start = time.perf_counter()
                        if arm == "table_first900" or (small and arm in {"table_first160", "table_or_rows160"}):
                            text = full
                        elif arm == "table_first160":
                            text = raw.packet(q["question"], "raw_multiscale", 160)["text"]
                        else:
                            _, text = t.packet(q["question"], t.rank(q["question"]), 160, "ranked_rows")
                        elapsed = (time.perf_counter() - start) * 1000
                        source = plans[case]["route"] if arm == "table_or_rows160" else arm
                        assert q[source]["text"] == text
                        if rep:
                            samples.append(dict(id=case, arm=arm, fits=small, ms=elapsed))
            finally:
                t.close()
                raw.close()
                engine.close()
    metrics = {}
    for key, rows in [
        ("all", samples),
        ("largerThan160", [z for z in samples if not z["fits"]]),
        ("fits160", [z for z in samples if z["fits"]]),
    ]:
        groups = defaultdict(list)
        for r in rows:
            groups[r["arm"]].append(r["ms"])
        metrics[key] = {name: summarize(vals) for name, vals in groups.items()}
    study.write_once(
        out / "warm-table-timings.json",
        dict(
            freezeSHA256=study.filehash(out / "freeze.json"),
            routingSHA256=study.filehash(out / "source-routing-plan.json"),
            repetitions=6,
            discardedWarmup=1,
            beforeLoad=list(before),
            afterLoad=list(os.getloadavg()),
            metrics=metrics,
            samples=samples,
            scope="Wall time on a shared host for a known source with local indexes and original table text resident. "
            "Ranking embeds every query. A table that fits can return its precomputed text. "
            "No network, model answering, SDK serialization, or storage fetch in this timing.",
        ),
    )
    print({k: {a: round(v["p50"], 3) for a, v in vs.items()} for k, vs in metrics.items()})


if __name__ == "__main__":
    run()
