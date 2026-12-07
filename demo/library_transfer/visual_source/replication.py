"""Compare both independent known-page samples with model usage and source-clustered uncertainty."""

import sys
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

sys.path.insert(0, str(study.HERE))
from paired_resource_costs import estimate  # noqa: E402


def run():
    data = defaultdict(dict)
    sources, panels, hashes = {}, {}, {}
    for panel in "ab":
        root = study.root_for("visual-" + panel)
        inputs = {r["id"]: r for r in study.read(root / "inputs.json")}
        answers = {(r["id"], r["tier"], r["arm"]): r for r in study.read(root / "answers.json")}
        reviews = study.read(root / "reviews.json")["rows"]
        assert len(reviews) == len(answers) == 192 and not set(inputs).intersection(sources)
        hashes[panel] = {f: study.filehash(root / f) for f in ("answers.json", "reviews.json", "inputs.json")}
        for q, r in inputs.items():
            sources[q] = r["document"]
            panels[q] = panel.upper()
        for r in reviews:
            q, t, a = r["id"], r["tier"], r["arm"]
            receipt = answers[q, t, a]
            assert all(receipt[k] == r[k] for k in receipt)
            data[t, q][a] = dict(**r, genre=panels[q], followupCalls=0)
    assert len(set(sources.values())) == len(sources) == 48
    groups = {"all": data}
    for p in "AB":
        groups[p] = {key: r for key, r in data.items() if panels[key[1]] == p}
    for t in study.native.MODELS:
        groups[t] = {key: r for key, r in data.items() if key[0] == t}
    report = {}
    for label, subset in groups.items():
        stats = {}
        for arm in ("ocr", "page", "serial", "layout"):
            rs = [v[arm] for v in subset.values()]
            stats[arm] = dict(
                n=len(rs),
                correct=sum(r["correct"] for r in rs),
                supported=sum(r["supported"] for r in rs),
                meanModelTokens=mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rs),
                medianSessionSeconds=median(r["elapsedMs"] for r in rs) / 1000,
            )
        report[label] = dict(
            methods=stats,
            pageVs={a: paired(subset, a, "page", sources) for a in ("ocr", "serial", "layout")},
            resourceVsOCR=estimate(subset, sources, panels, "page", "ocr"),
        )
    out = study.RECORDS / "visual-page-replication.json"
    study.write_once(
        out,
        dict(
            sources=hashes,
            questions=len(sources),
            groups=report,
            scope="Questions concern one identified original scanned page. Every arm received the same "
            "OCR opening and prompt. Visual arms additionally received an image. Wall times reflect "
            "shared host load and the two panels ran under different conditions.",
        ),
    )
    print(report["all"], flush=True)


if __name__ == "__main__":
    run()
