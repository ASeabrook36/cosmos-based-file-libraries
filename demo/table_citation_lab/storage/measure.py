"""Measure archive storage and point reads from recorded answers and controlled table densities."""

from __future__ import annotations

import argparse
import gzip
import json
import random
import shutil
import statistics
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from fli_demo.compact_table_citations_mcp import CompactRowServer, fingerprint
from fli_demo.table_evidence_archive import TableEvidenceArchive

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "demo/table_citation_lab"
RESULTS = ROOT / "records/table-citation-lab-20261206"
LAYOUTS = ("inline", "shared")
FAMILIES = ("noaa", "palmer")
ROWS_PER_ANSWER = 8


@contextmanager
def reader_at(corpus, lib):
    reader = CompactRowServer(corpus, library_id=lib)
    try:
        yield reader
    finally:
        reader.library.db.close()
        if reader.grid:
            reader.grid.db.close()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def scenarios_for(reader, density):
    selected = []
    per_header = {}
    for doc, row in sorted(reader.row_index):
        key = reader.local.tables[doc, row].key
        used = per_header.get(key, 0)
        if density is None or used < density:
            selected.append(reader.citation_aliases.issue(reader.target(doc, row)))
            per_header[key] = used + 1
    return [
        reader.bind_answer("Source measurements [" + ", ".join(selected[start : start + ROWS_PER_ANSWER]) + "].")
        for start in range(0, len(selected), ROWS_PER_ANSWER)
    ]


def clock_reads(store, pairs):
    # All scheduled reads occur through the public API on one newly reopened local connection.
    chosen = random.Random(61021).sample(pairs, k=min(128, len(pairs)))
    out = {}
    for mode in ("alias_in_saved_answer", "canonical"):
        times, byte_counts, checks = [], [], []
        counts = None
        for aid, alias, target in chosen:
            args = {"citation": alias, "answer_id": aid} if mode == "alias_in_saved_answer" else {"citation": target}
            before = time.perf_counter_ns()
            receipt = store.open(**args)
            times.append((time.perf_counter_ns() - before) / 1e6)
            assert receipt["citation"] == target and len(receipt["sources"]) == 2
            current = dict(store.last_reads)
            assert counts in (None, current)
            counts = current
            checks.append(fingerprint(receipt))
            byte_counts.append(store.last_bytes)
        out[mode] = {
            "opens": len(chosen),
            "pointReadsPerOpen": counts,
            "itemBytesReadMedian": statistics.median(byte_counts),
            "localMsMedian": round(statistics.median(times), 4),
            "localMsP95": round(sorted(times)[int(0.95 * (len(times) - 1))], 4),
            "receiptDigest": fingerprint(checks),
        }
    assert out["alias_in_saved_answer"]["receiptDigest"] == out["canonical"]["receiptDigest"]
    return out


def measure(tmp, tag, reader, bindings):
    assert bindings
    layouts = {}
    for layout in LAYOUTS:
        path = tmp / f"{tag}-{layout}.sqlite"
        pairs = []
        with TableEvidenceArchive(path, reader.library_id, layout=layout) as store:
            then = time.perf_counter()
            for binding in bindings:
                aid = store.save(reader, binding)
                pairs.extend((aid, alias, target) for alias, target in binding["citations"].items())
            write_ms = (time.perf_counter() - then) * 1000
            inventory = store.inventory()
        with TableEvidenceArchive(path, reader.library_id, layout=layout) as store:
            opens = clock_reads(store, pairs)
        layouts[layout] = {
            "inventory": inventory,
            "itemBytes": sum(v["bytes"] for v in inventory.values()),
            "databaseFileBytes": path.stat().st_size,
            "saveLocalMs": round(write_ms, 1),
            "reading": opens,
        }
    a, b = (layouts[k] for k in LAYOUTS)
    assert a["reading"]["canonical"]["receiptDigest"] == b["reading"]["canonical"]["receiptDigest"]
    return {
        "scenario": tag,
        "libraryId": reader.library_id,
        "availableDocuments": len(reader.doc_keys),
        "availableRows": len(reader.row_index),
        "submittedAnswers": len(bindings),
        "bindingSetDigest": fingerprint([x["bindingSHA256"] for x in bindings]),
        "layouts": layouts,
        "itemBytesSavedWithSharing": a["itemBytes"] - b["itemBytes"],
        "percentItemBytesSaved": round((1 - b["itemBytes"] / a["itemBytes"]) * 100, 2),
    }


def synthetic(path, count):
    path.mkdir()
    for n in range(count // 250):
        text = [f"# Maintenance register {n + 1:03d}", ""]
        for block in range(5):
            text.extend(
                (
                    f"## Inspection block {block + 1}",
                    "",
                    "| Site | Region | Inspection month | Samples inspected | Passed samples | Threshold (mg/L) |",
                    "| --- | --- | --- | --- | --- | --- |",
                )
            )
            for offset in range(50):
                i = n * 250 + block * 50 + offset
                text.append(
                    f"| Station {i + 1:05d} | Subdistrict {i % 17 + 1} | 2025-{1 + i % 12:02d} | "
                    f"{81 + i % 24} | {79 + i % 23} | {i % 3 + 1}.{i % 10} |"
                )
            text.append("")
        (path / f"register-{n + 1:03d}.md").write_text("\n".join(text) + "\n")


def examples(dst, tmp, traces, reader):
    # Store one selected two-source answer read from the completed, sealed trial.
    entry = next(x for x in traces if x["id"] == "W02")
    binding = entry["binding"]["saved"]
    path = tmp / "presentation.sqlite"
    with TableEvidenceArchive(path, reader.library_id) as store:
        aid = store.save(reader, binding)
    with TableEvidenceArchive(path, reader.library_id) as store:
        assert store.open_answer(aid) == binding
        openings = {a: store.open(answer_id=aid, citation=a) for a in binding["citations"]}
        for alias, receipt in openings.items():
            assert receipt == reader.call("open_row_citation", {"citation": binding["citations"][alias]})
    dump(
        dst / "example.json",
        {
            "sourceTrace": "records/table-citation-lab-20261206/luna/traces.json.gz",
            "id": entry["id"],
            "model": entry["model"],
            "arm": entry["arm"],
            "question": entry["question"],
            "libraryId": reader.library_id,
            "answerId": aid,
            "openings": openings,
        },
    )
    dump(dst / "example-binding.json", binding)
    shutil.copyfile(path, dst / "example.sqlite")


def run(tmp, out):
    with gzip.open(RESULTS / "luna" / "traces.json.gz", "rt") as fh:
        traces = [t for t in json.load(fh) if t["arm"] == "compact"]
    assert len(traces) == 20
    measurements = []
    for family in FAMILIES:
        lib = "transfer-" + family
        with reader_at(LAB / "fixture" / family / "originals", lib) as reader:
            actual = sorted((x for x in traces if x["family"] == family), key=lambda x: x["id"])
            bindings = [x["binding"]["saved"] for x in actual]
            assert all(b["citations"] and not b["unresolved"] for b in bindings)
            measurements.append(measure(tmp, f"{family}-recorded", reader, bindings))
            for density in (1, 2, None):
                measurements.append(
                    measure(tmp, f"{family}-{density or 'all'}-per-header", reader, scenarios_for(reader, density))
                )
            if family == "noaa":
                examples(out, tmp, actual, reader)
    for n in (1_000, 10_000):
        path = tmp / f"synthetic-{n}"
        synthetic(path, n)
        with reader_at(path, "maintenance-register") as reader:
            assert len(reader.row_index) == n
            measurements.append(measure(tmp, f"synthetic-{n}", reader, scenarios_for(reader, None)))
    dump(out / "measurement.json", {"format": 1, "scenarios": measurements})


def deterministic(x):
    if isinstance(x, dict):
        return {
            k: deterministic(v)
            for k, v in x.items()
            if k not in {"localMsMedian", "localMsP95", "saveLocalMs", "databaseFileBytes"}
        }
    if isinstance(x, list):
        return [deterministic(v) for v in x]
    return x


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=RESULTS / "storage")
    cli.add_argument(
        "--verify", action="store_true", help="Rebuild in a temporary directory and compare stable measurements"
    )
    opts = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix="fli-table-archive-") as temp:
        tmp = Path(temp)
        destination = tmp / "verify" if opts.verify else opts.output
        destination.mkdir(parents=True, exist_ok=True)
        run(tmp, destination)
        if opts.verify:
            for name in ("measurement.json", "example.json", "example-binding.json"):
                assert deterministic(json.loads((destination / name).read_bytes())) == deterministic(
                    json.loads((opts.output / name).read_bytes())
                ), name
            example = json.loads((destination / "example.json").read_bytes())
            with TableEvidenceArchive(opts.output / "example.sqlite", example["libraryId"]) as store:
                assert {
                    a: store.open(answer_id=example["answerId"], citation=a) for a in example["openings"]
                } == example["openings"]
            print("All ten storage scenarios and the archived answer reproduced.")
        else:
            print(destination)


if __name__ == "__main__":
    main()
