"""Matched fresh-process build and warm-query costs on the previously consumed five and 54 source libraries."""

import argparse
import hashlib
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from screen_flat_development import CASES, EXPECTED, ROOT

from fli_demo.file_library_mcp import covered
from fli_demo.section_mcp import encoded
from fli_demo.tabular_library_mcp import TabularServer

FILES = ("breakdown.docx", "rates26.xlsx", "rates27.xlsx", "zip26.xlsx", "zip27.xlsx")
MODES = ("indexed", "tabular")


def digest(body):
    return hashlib.sha256(body).hexdigest()


def describe(values):
    xs = sorted(values)
    return {"n": len(xs), "median": round(median(xs), 4), "p95": round(xs[math.ceil(0.95 * len(xs)) - 1], 4)}


def one(corpus, mode, seed, repeats):
    start = perf_counter_ns()
    s = TabularServer(corpus, mode)
    built = (perf_counter_ns() - start) / 1e6
    names = list(CASES)
    rng = random.Random(seed)
    trials = {k: [] for k in names}
    structure = {}
    for rep in range(repeats + 1):
        rng.shuffle(names)
        for name in names:
            t = perf_counter_ns()
            packet = s.call("search_passages", {"query": CASES[name]})
            elapsed = (perf_counter_ns() - t) / 1e6
            if rep:
                trials[name].append(round(elapsed, 5))
            else:
                body = encoded(packet).encode()
                observed = covered(packet["sources"])
                meta = packet.get("indexedRows", {})
                structure[name] = {
                    "payloadBytes": len(body),
                    "payloadSHA256": digest(body),
                    "sourceRanges": len(packet["sources"]),
                    "sourceLines": len(observed),
                    "includedRowPostings": meta.get("includedRows", 0),
                    "presentTargetRows": sum((d, n) in observed for d, n, _, _ in EXPECTED.get(name, ())),
                }
    return {"buildMs": round(built, 4), "warmMs": trials, "packets": structure}


def original_subset(corpus, folder, originals):
    source = corpus.parent / "provenance"
    manifest = json.loads((source / "manifest.json").read_bytes())
    if sorted(manifest["originals"]) != sorted(FILES):
        raise ValueError("The five complete development originals are required")
    c = folder / "corpus"
    p = folder / "provenance"
    c.mkdir(parents=True)
    p.mkdir()
    for name, m in manifest["snapshots"].items():
        content = (corpus / name).read_bytes()
        coords = (source / (name + ".json.gz")).read_bytes()
        if (
            digest(content) != m["sha256"]
            or digest(coords) != m["mapSHA256"]
            or m.get("availableRows") != m.get("selectedRows")
        ):
            raise ValueError("Incomplete or mismatched source-bound development fixture")
        (c / name).write_bytes(content)
        (p / (name + ".json.gz")).write_bytes(coords)
    shutil.copyfile(source / "manifest.json", p / "manifest.json")
    hashes = {n: rec["sha256"] for n, rec in manifest["originals"].items()}
    if originals and any(digest((originals / n).read_bytes()) != h for n, h in hashes.items()):
        raise ValueError("An original Office file failed the source-digest check")
    return c, hashes


def report(raw, packets):
    pairs = len(raw)
    modes = {}
    for mode in MODES:
        all_ms = [v for pair in raw for times in pair[mode]["warmMs"].values() for v in times]
        byq = {k: describe([v for pair in raw for v in pair[mode]["warmMs"][k]]) for k in CASES}
        modes[mode] = {
            "buildMs": describe([pair[mode]["buildMs"] for pair in raw]),
            "warmMs": describe(all_ms),
            "perQuestion": {k: {"warmMs": byq[k], **packets[mode][k]} for k in CASES},
        }
    diff = [r["tabular"]["buildMs"] - r["indexed"]["buildMs"] for r in raw]
    pq = {k: [median(row["tabular"]["warmMs"][k]) - median(row["indexed"]["warmMs"][k]) for row in raw] for k in CASES}
    return {
        "matchedProcessPairs": pairs,
        "totalTimedWarmRequests": sum(v["warmMs"]["n"] for v in modes.values()),
        "pairedTabularMinusIndexedBuildMs": describe(diff),
        "tabularBuildSlowerPairs": sum(v > 0 for v in diff),
        "perQuestionPairedWarmMedianDifferencesMs": {k: describe(v) for k, v in pq.items()},
        "modes": modes,
        "measuredPairs": raw,
    }


def benchmark(args):
    mixed = args.corpus.resolve()
    count = len(list(mixed.glob("*.md")))
    if count != 54:
        raise ValueError("Use the consumed 54-source development projection")
    seed = 715036
    script = Path(__file__).resolve()

    def worker(c, mode, order):
        out = subprocess.run(
            [
                sys.executable,
                str(script),
                "--corpus",
                str(c),
                "--worker",
                mode,
                "--seed",
                str(order),
                "--repeats",
                str(args.repeats),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode:
            raise RuntimeError(out.stderr[-2000:])
        return json.loads(out.stdout)

    with tempfile.TemporaryDirectory(prefix="fli-flat-development-") as tmp:
        five, hashes = original_subset(mixed, Path(tmp) / "five", args.originals)
        scopes = {"five": five, "mixed54": mixed}
        packets = {k: {} for k in scopes}
        timings = {k: [] for k in scopes}
        for label, c in scopes.items():
            for mode in MODES:
                packets[label][mode] = worker(c, mode, seed)["packets"]
        for p in range(args.pairs):
            names = list(scopes)
            order = MODES if p % 2 == 0 else tuple(reversed(MODES))
            if p % 2:
                names.reverse()
            for name in names:
                row = {"order": order, "querySeed": seed + p}
                for mode in order:
                    result = worker(scopes[name], mode, seed + p)
                    assert result.pop("packets") == packets[name][mode]
                    row[mode] = result
                timings[name].append(row)
            print(f"{p + 1}/{args.pairs} matched build pairs complete for each corpus", file=sys.stderr, flush=True)
    impl = [
        "src/fli_demo/indexed_library_mcp.py",
        "src/fli_demo/tabular_library_mcp.py",
        "src/fli_demo/flat_tabular_rows.py",
    ]
    return {
        "study": (
            "Local matched cost on the consumed GSA and mixed libraries. Controlled host workload was not exclusive."
        ),
        "design": {
            "processes": (
                "Each condition uses a fresh Python process with warm OS file cache. "
                "Construction excludes process creation and Python imports."
            ),
            "order": (
                "Conditions alternate AB/BA and corpus order alternates. One unmeasured build/condition/corpus "
                "warms filesystem caches. No two measured workers run concurrently."
            ),
            "queries": (
                "Same 16 development questions in a seeded shuffled order per pair. One complete warm-up pass, "
                "followed by repeated timed searches. Packet serialization and validation are outside the clock."
            ),
            "p95": (
                "Nearest-rank 95th percentile. Matched warm differences use each question’s median "
                "within its paired fresh processes."
            ),
            "modelCalls": 0,
            "azureSpend": 0,
            "pairsPerCorpus": args.pairs,
            "timedRepeatsPerQueryPerProcess": args.repeats,
            "seed": seed,
        },
        "originalOfficeSHA256": hashes,
        "originalFilesChecked": bool(args.originals),
        "implementationSHA256": {f: digest((ROOT / f).read_bytes()) for f in impl},
        "corpora": {n: report(r, packets[n]) for n, r in timings.items()},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--originals", type=Path)
    p.add_argument("--pairs", type=int, default=12)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--worker", choices=MODES)
    p.add_argument("--seed", type=int, default=715036)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    if a.worker:
        print(json.dumps(one(a.corpus, a.worker, a.seed, a.repeats)))
    else:
        result = benchmark(a)
        a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
