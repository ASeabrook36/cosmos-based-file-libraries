"""Measure local OCR's paired effect on the original-file and original-page search targets."""

from collections import defaultdict
from pathlib import Path

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import ocr_control, prepare, search


def found(row, method, metric, k):
    pages = {page for doc, page in row["ranked"][method][:k] if doc == row["document"]}
    if metric == "file":
        return bool(pages)
    if not row["answerable"] or not row["refs"]:
        return None
    return set(row["refs"]).issubset(pages)


def run():
    inputs = [folder / "library-discovery.json" for folder in (prepare.OUT, ocr_control.OUT)]
    before, after = [{r["id"]: r for r in study.read(f)["rows"]} for f in inputs]
    assert before.keys() == after.keys() and len(before) == 226
    metadata = {m["name"]: m for m in study.read(prepare.OUT / "selection.json")["files"]}
    changed = {}
    for name in metadata:
        old, new = search.read_pages(name), ocr_control.recognize(name)
        changed[name] = [i for i, (x, y) in enumerate(zip(old, new, strict=True), 1) if x != y]
    results = {}
    for method in ("passage", "page"):
        for metric, cut in (("file", 1), ("allPages", 1), ("allPages", 5)):
            rows = defaultdict(dict)
            docs = {}
            for key, prior in before.items():
                current = after[key]
                assert all(prior[k] == current[k] for k in ("document", "panel", "answerable", "refs"))
                name = prior["document"]
                for arm, item in (("raw", prior), ("ocr", current)):
                    result = found(item, method, metric, cut)
                    if result is not None:
                        rows["source", key][arm] = {"genre": metadata[name]["genre"], "supported": result}
                        docs[key] = name
            groups = {}
            for g in ("all", "A", "B", "changedOriginal", "unchangedOriginal"):
                selected = {
                    (t, q): r
                    for (t, q), r in rows.items()
                    if g == "all"
                    or before[q]["panel"] == g
                    or g == ("changedOriginal" if changed[docs[q]] else "unchangedOriginal")
                }
                groups[g] = {
                    "n": len(selected),
                    "before": sum(r["raw"]["supported"] for r in selected.values()),
                    "after": sum(r["ocr"]["supported"] for r in selected.values()),
                    "paired": paired(selected, "raw", "ocr", docs),
                }
            results[f"{method}/{metric}@{cut}"] = groups
    report = {
        "method": "Unscoped 28-file search. Published 1-based physical labels as supplied. The assigned-file "
        "outcome uses all questions. The all-pages outcome uses 193 answerable questions with page labels. "
        "Source discovery is measured separately from final model answers.",
        "inputs": [study.filehash(f) for f in inputs],
        "program": study.filehash(Path(__file__)),
        "cost": study.read(ocr_control.OUT / "ingestion-cost.json"),
        "changedPagesByOriginal": changed,
        "results": results,
    }
    study.write_once(ocr_control.OUT / "paired-source-effect.json", report)
    for k, data in results.items():
        x = data["all"]
        print(k, x["n"], x["before"], x["after"], x["paired"]["pairedClusterBootstrap95PP"])


if __name__ == "__main__":
    run()
