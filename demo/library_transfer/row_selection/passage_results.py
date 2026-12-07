"""Summarize source-only ordinary-search coverage, retaining original source and rank receipts."""

import argparse
from statistics import mean, median

from demo.library_transfer.eval import study

from . import passages


def summarize(kind):
    root = passages.OUT
    folders = sorted((root / kind).glob("*.json"))
    assert len(folders) == 10
    primary = study.read(passages.selection.OUT / "results.json")
    ordinary = []
    for path in folders:
        record = study.read(path)
        assert record["design"] == study.filehash(root / "design.json")
        ordinary.extend(record["questions"])
    ids = {v["id"] for v in ordinary}
    assert len(ordinary) == len(ids) == 21
    cases = {}
    for name, digest in primary["checks"].items():
        path = passages.selection.OUT / "databases" / name
        assert study.filehash(path) == digest
        for r in study.read(path)["rows"]:
            if r["id"] in ids:
                cases[r["id"]] = r
    assert len(cases) == len(ids)
    large = {
        i
        for i, v in cases.items()
        if v["exact"] and v["goldRows"] > 0 and (v.get("wholeTableTokens") is None or v["wholeTableTokens"] > 5000)
    }
    assert len(large) == 12
    cohorts = {
        "all21": ids,
        "returned15": {i for i in ids if cases[i]["exact"]},
        "largePositive12": large,
        "refused6": {i for i in ids if not cases[i]["exact"]},
    }
    evidence = {}
    table_lines = []
    for group, included in cohorts.items():
        rows = [r for r in ordinary if r["id"] in included]
        evidence[group] = {}
        for b in passages.BUDGETS:
            evidence[group][b] = {}
            for name in ("flat", "near"):
                measures = [r["methods"][str(b)][name] for r in rows]
                assert all(m["packet"]["tokens"] <= b for m in measures)
                zz = {k: sum(m["measure"][k] for m in measures) for k in passages.FIELDS}
                zz.update(
                    cases=len(rows),
                    meanPacketTokens=mean(m["packet"]["tokens"] for m in measures),
                    medianVisibleRows=median(m["measure"]["visibleRows"] for m in measures),
                    meanFractionOfOriginalRowsShown=mean(
                        m["measure"]["visibleRows"] / nrows(r, root) for m, r in zip(measures, rows, strict=True)
                    ),
                )
                evidence[group][b][name] = zz
                table_lines.append(
                    f"| {group} | {b:,} | {name} | {zz['slotsAnywhere']} | {zz['actualResultRows']} | "
                    f"{zz['completeQueryProof']} | {zz['meanPacketTokens']:.0f} |"
                )
    idxs = [study.read(f) for f in sorted((root / "indexes").glob("*.json"))]
    results = dict(
        kind=kind,
        design=study.filehash(root / "design.json"),
        originalIndexRows=sum(x["rows"] for x in idxs),
        passages=sum(x["passages"] for x in idxs),
        originalTableCount=len(idxs),
        groups=evidence,
        files={p.name: study.filehash(p) for p in folders},
        originalOperationCounts={k: sum(cases[i]["exact"] for i in v) for k, v in cohorts.items()},
        largePositive=sorted(large),
    )
    study.write_once(root / (kind + "-results.json"), results)
    label = {
        "bm25": "BM25",
        "rerank128": "BM25 with MiniLM reranking of its first 128 hits",
        "hybrid": "full-corpus BM25 and MiniLM rank fusion",
    }[kind]
    source = f"{results['originalIndexRows']:,} original rows in {len(idxs)} named SQLite tables"
    paras = [
        f"# Ordinary {label} passage coverage on KaggleDBQA",
        "",
        f"Every original question searched its correct named table. The ordinary controls ranked passages using only the natural wording. The verified selection tool was given the translated publisher program. Both read the same {source}. The output budget includes original row identifiers and field labels.",
        "",
        "| Cohort | Evidence budget | Passage method | All values present anywhere | All result rows witnessed | Full source or declared-unique proof | Mean visible tokens |",
        "|---|---:|---|---:|---:|---:|---:|",
        *table_lines,
        "",
        "The three evidence columns answer different questions. A value mentioned in another column can satisfy the first. The second requires all projected tuples, with duplicate counts, on original rows that genuinely match the source query and its extremum or sort where relevant. A distinct value may be witnessed by any qualifying original row. This test gives passages credit regardless of their display order. The last column credits the entire source or a positive equality lookup on an explicitly unique source key. It is a conservative source-completeness test. A model could reasonably answer a simple lookup after reading one clear row.",
        "",
        "The operation returned complete and independently verified answers for 15 of 21; all 15 were nonempty. Twelve of these fifteen came from tables that exceeded 5,000 tokens. The remaining six plans exceeded the operation’s 32-row cap. Their rows remain in the all-question comparison. The results measure evidence access with a supplied table and an oracle operation plan. No agent selected an operation or answered a question in this experiment.",
        "",
        f"[Counts and original receipt hashes]({kind}-results.json) · [Original 21-case selection](../programs.json) · [Verified operation coverage](../verified-results.json)",
    ]
    path = root / (kind + "-readout.md")
    txt = "\n".join(paras) + "\n"
    if path.exists():
        assert path.read_text() == txt
    else:
        path.write_text(txt)
    print(kind, {g: {b: m["flat"]["actualResultRows"] for b, m in v.items()} for g, v in evidence.items()}, flush=True)


def nrows(r, root):
    # Original table names are unique across the ten selected sources.
    found = list((root / "indexes").glob("*--" + r["source"] + ".json"))
    assert len(found) == 1
    return study.read(found[0])["rows"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["bm25", "rerank128", "hybrid"])
    summarize(cli.parse_args().kind)
