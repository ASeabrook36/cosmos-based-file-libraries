"""Measure local reader construction, binding an existing answer, and opening a saved ordinary citation."""

import gzip
import json
import statistics
import tempfile
import time
from pathlib import Path

import trial

from demo.table_citation_lab.native import prepare
from fli_demo.file_library_import import build
from fli_demo.table_answer_client import TableAnswerClient
from fli_demo.tabular_library_mcp import TabularServer


def elapsed(fn):
    start = time.perf_counter_ns()
    result = fn()
    return (time.perf_counter_ns() - start) / 1e6, result


def times(values):
    return dict(samples=len(values), medianMs=round(statistics.median(values), 4), maxMs=round(max(values), 4))


def measure(corpus, library, originals, question, answer):
    baseline = []
    startup = []
    for _ in range(7):
        t, base = elapsed(lambda: TabularServer(corpus))
        baseline.append(t)
        base.library.db.close()
        if base.grid:
            base.grid.db.close()
        t, ui = elapsed(lambda: TableAnswerClient(corpus, library, originals=originals))
        startup.append(t)
        ui.close()
    with TableAnswerClient(corpus, library, originals=originals) as ui:
        ui.search(question)
        binding = ui.bind(answer)
        assert binding["links"]
        bind, opening = [], []
        for _ in range(101):
            t, b = elapsed(lambda: ui.bind(answer))
            bind.append(t)
            assert b == binding
            t, received = elapsed(lambda: ui.open(binding, 1))
            opening.append(t)
        return dict(
            ordinaryStartup=times(baseline),
            withOpenerStartup=times(startup),
            bind=times(bind),
            open=times(opening),
            links=len(binding["links"]),
            openedJsonBytes=len(json.dumps(received, ensure_ascii=False, separators=(",", ":")).encode()),
        )


def main():
    out = {}
    for series, qid, family in (("fresh", "W10", "noaa"), ("line-transfer", "M04", "mileage")):
        base = trial.OUT if series == "fresh" else trial.OUT / "line-transfer"
        root = trial.HERE if series == "fresh" else trial.HERE / "autolink"
        rows = json.loads(gzip.decompress((base / "luna/traces.json.gz").read_bytes()))
        if qid == "M04":
            rows = json.loads(gzip.decompress((base / "sol/traces.json.gz").read_bytes()))
        r = next(r for r in rows if r["id"] == qid and r["arm"] == "current")
        out[series] = measure(root / "fixture" / family / "originals", family, None, r["question"], r["answer"])
    with tempfile.TemporaryDirectory() as tmp:
        corpus = Path(tmp) / "index"
        orig = prepare.HERE / "originals"
        build(orig, corpus)
        r = next(
            a for a in prepare.read(prepare.RECORD / "luna/answers.json") if a["arm"] == "current" and a["id"] == "m3"
        )
        out["office"] = measure(corpus / "corpus", prepare.LIB, orig, r["question"], r["answer"])
    print(out)
    trial.save(trial.OUT / "client-timing.json", out)


if __name__ == "__main__":
    main()
