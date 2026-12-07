"""Time bounded local source attachment when many unrelated documents share an authored title."""

import argparse
import math
import statistics
import tempfile
import time
from pathlib import Path

from quota_cli import digest, save

from fli_demo.governing_context import GoverningContext
from fli_demo.masthead_context import MastheadContext
from fli_demo.section_discovery import load_sections
from fli_demo.source_context import SourceContext

CASES = ("unique titles", "different branch pairs", "identical mastheads")


def letters(index):
    result = ""
    while True:
        index, remainder = divmod(index, 26)
        result = chr(ord("A") + remainder) + result
        if not index:
            return result
        index -= 1


def benchmark(size, mode, reps):
    with tempfile.TemporaryDirectory(prefix="fli-masthead-bench-") as work:
        corpus = Path(work)
        for n in range(size):
            title = "Loan Desk Instructions" if mode != "unique titles" else "Loan Desk " + letters(n)
            branch = "Elm" if mode == "identical mastheads" else letters(n // 2)
            day = 2 if mode == "identical mastheads" else 2 + n % 2
            (corpus / f"source-{n:05}.md").write_text(
                f"# {title}\n\nClover Guild · {branch} chapter · {day} March 2027\n\n## Returns\n\n"
                "For a slate return, put the sample at the blue counter.\n"
            )
        begin = time.perf_counter()
        sections = load_sections(corpus)
        local = SourceContext(sections)
        baseline = time.perf_counter() - begin
        begin = time.perf_counter()
        v2 = GoverningContext(local)
        index_v2 = time.perf_counter() - begin
        begin = time.perf_counter()
        v3 = MastheadContext(local)
        index_v3 = time.perf_counter() - begin
        selected = {f"source-{n:05}.md" for n in (0, size // 3, size - 2)}
        seeds = [s.evidence(s.end, s.end) for s in sections if len(s.path) == 3 and s.document.name in selected]
        q = "Where should the clerk put a returned slate?"
        readers = {"governing": v2, "masthead": v3}
        for reader in readers.values():
            reader.attachments(seeds, q)
        samples = {k: [] for k in readers}
        attached = {}
        for rep in range(reps):
            order = list(readers) if rep % 2 == 0 else list(reversed(readers))
            for name in order:
                start = time.perf_counter_ns()
                chosen = readers[name].attachments(seeds, q)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                samples[name].append(elapsed)
                docs = sorted({doc for doc, _ in chosen})
                if name in attached:
                    assert attached[name] == docs
                attached[name] = docs
        allowed = (
            selected | {f"source-{int(name[7:12]) ^ 1:05}.md" for name in selected}
            if mode == "different branch pairs"
            else selected
        )
        assert set(attached["masthead"]) <= allowed
        return {
            "size": size,
            "mode": mode,
            "fixedOriginalHits": len(seeds),
            "reps": reps,
            "commonSourceIndexSeconds": round(baseline, 4),
            "addedIndexSeconds": {"governing": round(index_v2, 4), "mastheadIncludingGoverning": round(index_v3, 4)},
            "attachedDocuments": {k: len(v) for k, v in attached.items()},
            "localAttachmentMilliseconds": {
                k: {"median": round(statistics.median(v), 3), "p95": round(sorted(v)[math.ceil(0.95 * len(v)) - 1], 3)}
                for k, v in samples.items()
            },
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--sizes", nargs="+", type=int, default=[64, 256, 1024])
    p.add_argument("--reps", type=int, default=21)
    a = p.parse_args()
    if a.reps < 5 or any(n < 8 or n % 2 for n in a.sizes):
        p.error("Use even sizes ≥8 and at least five repetitions")
    result = [benchmark(n, mode, a.reps) for n in a.sizes for mode in CASES]
    save(
        a.output,
        {
            "implementationSHA256": digest(Path(__file__).read_bytes()),
            "measurements": result,
            "scope": "Fixed three original source hits after ranking. Warm interleaved calls with concurrent "
            "local workload. Index times exclude file generation. No model, service or Cosmos calls.",
        },
    )
    for r in result:
        print(r["size"], r["mode"], r["localAttachmentMilliseconds"])


if __name__ == "__main__":
    main()
