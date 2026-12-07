"""Census reading choices across every source line, checking table openings against independent native grid values."""

from collections import Counter
from pathlib import Path
from time import perf_counter

from demo.library_transfer.capability_panel import fixtures
from demo.library_transfer.citations import cells
from demo.library_transfer.eval import study

from .manifest import SourceMap


def normalized(row):
    return [fixtures.norm(str(x)) for x in row]


def run():
    root = fixtures.OUT
    archive = study.read(root / "selection.json")
    assert all(study.filehash(fixtures.ARCHIVE / k) == v for k, v in archive["inputs"].items())
    prior = {}
    for r in study.read(fixtures.ARCHIVE / "finqa-test.json"):
        prior.setdefault(r["filename"], r)
    results = {}
    by = {}
    elapsed = 0
    for name, meta in archive["sources"].items():
        path = root / "corpus" / name
        assert study.filehash(path) == meta["sha256"]
        original = path.read_text()
        st = perf_counter()
        regions = SourceMap(name, original, revision=meta["sha256"])
        elapsed += perf_counter() - st
        kinds = {r.kind for r in regions.regions.values()}
        counts = Counter()
        original_rows = 0
        if meta["genre"] == "financial":
            grid = prior[meta["upstream"]]["table_ori"]
            original_rows = len(grid) - 1
        for line, value in enumerate(regions.lines, 1):
            if not value.strip():
                continue
            offers = regions.offers(line, line)
            available = {o["kind"] for o in offers}
            counts["nonblankLines"] += 1
            counts["fileKindHints"] += len(kinds)
            counts["regionKindHints"] += len(available)
            counts["fileOnlyKinds"] += len(kinds - available)
            counts["linesWithInapplicableFileKind"] += bool(kinds - available)
            for k in available:
                counts["linesWith" + k.title()] += 1
            for o in offers:
                if o["kind"] != "table" or o["anchorLine"] != line or meta["genre"] != "financial":
                    continue
                opened = regions.open(o["handle"], line, 6000)
                assert opened["evidence"]

                header, row = [normalized(cells(s["text"])) for s in opened["sources"]]
                assert header == normalized(grid[0])
                n = line - o["startLine"] - 1
                assert row == normalized(grid[n]), (name, line)
                counts["nativeRowsAndFirstHeaderReopened"] += 1
        results[name] = dict(
            genre=meta["genre"], documentKinds=sorted(kinds), nativeGridDataRows=original_rows, **counts
        )
        by.setdefault(meta["genre"], Counter()).update(counts)
        by[meta["genre"]]["nativeGridDataRows"] += original_rows
        by[meta["genre"]]["documents"] += 1
    report = dict(
        sources=study.filehash(root / "selection.json"),
        parser=study.filehash(Path(__file__).with_name("manifest.py")),
        durationMs=round(1000 * elapsed, 2),
        families={k: dict(v) for k, v in by.items()},
        files=results,
        metric="Every nonblank projected source line is weighted once. Native tables are checked against "
        "the original publisher grid. A syntactically available action and a correct heading do not "
        "establish that it answers any particular question. Financial figures may also require prose.",
    )
    out = root / "source-capability-audit.json"
    if not out.exists():
        study.qc.save(out, report)
    else:
        assert study.read(out)["files"] == results
    print(by, flush=True)


if __name__ == "__main__":
    run()
