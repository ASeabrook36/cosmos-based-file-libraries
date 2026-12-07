"""Audit why file routing was easy, and show its sensitivity to genuinely related outside articles."""

import gzip
import json
import re
from collections import Counter
from statistics import median

import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader.engine import terms

from . import prepare
from . import scope_audit as audit


def provenance():
    where = audit.OUT / "projection-audit.json"
    if where.exists():
        return study.read(where)
    rows = {}
    for panel, n in zip("AB", audit.SHARDS, strict=True):
        root = prepare.OUT / panel
        meta = study.read(root / "documents.json")
        wanted = {m["textSHA256"]: k for k, m in meta.items()}
        titles = {m["title"] for m in meta.values()}
        proof = {}
        source = pq.ParquetFile(audit.shard(n))
        base = 0
        for batch in source.iter_batches(batch_size=12, columns=["document.title", "document.tokens"]):
            for i in range(len(batch)):
                doc = batch.column(0)[i]
                if doc["title"].as_py() not in titles:
                    continue
                d = doc.as_py()
                text, _, units = prepare.project(d["tokens"])
                h = prepare.h(text)
                if h not in wanted:
                    continue
                key = wanted[h]
                assert text == (root / "corpus" / key).read_text() and [list(z) for z in units] == meta[key]["units"]
                assert re.fullmatch(r"article-[0-9a-f]{18}\.md", key) and key == "article-" + h[:18] + ".md"
                proof[key] = dict(shard=n, row=base + i, sha256=h, title=d["title"])
            base += len(batch)
        assert proof.keys() == meta.keys()
        rows[panel] = proof
    study.write_once(where, rows)
    return rows


def contains(phrase, text):
    return bool(phrase) and (" " + phrase + " ") in (" " + text + " ")


def positions(order, target):
    return order.index(target) + 1 if target in order else None


def report():
    origins = provenance()
    outcomes = study.read(prepare.OUT / "outcomes.json")
    catalog = study.read(audit.OUT / "catalogue.json")
    metrics = []
    flags = []
    size = []
    examples = []
    for p in "AB":
        root = prepare.OUT / p
        meta = study.read(root / "documents.json")
        questions = study.read(root / "gold.json")
        title_runs = {r["id"]: r for r in study.read(audit.OUT / (p + "-title-orders.json"))}
        source = {d: (root / "corpus" / d).read_text() for d in meta}
        src_norm = {d: prepare.norm(t) for d, t in source.items()}
        titles = {d: prepare.norm(m["title"]) for d, m in meta.items()}
        title_terms = {d: set(terms(s)) for d, s in titles.items()}
        term_counts = Counter(t for words in title_terms.values() for t in words)
        results = {}
        for mode in ("original", "expanded"):
            f = audit.OUT / (p + "-" + mode + ".json")
            if f.exists():
                full = study.read(f)
                results[mode] = {r["id"]: r for r in full["rows"]}
                size.append(
                    dict(
                        panel=p,
                        mode=mode,
                        documents=full["documents"],
                        chunks=full["finePassages"],
                        newVectors=full["newlyInferredPassages"],
                        fts=full["indexFtsBytes"],
                        vectors=full["indexVectorBytes"],
                        seconds=full["buildSeconds"],
                        medianQueryMs=median(r["hybridMs"] for r in full["rows"]),
                    )
                )
        for q in questions:
            d = q["document"]
            uid = q["id"]
            raw = q["question"]
            text = prepare.norm(raw)
            title = titles[d]
            cat = q["category"]
            original = json.loads(gzip.decompress((root / "openings" / (uid + ".json.gz")).read_bytes()))
            assert original["question"] == uid
            confirmed = results.get("original", {}).get(uid)
            if confirmed:
                assert confirmed["hybrid"][0] == original["predictedFile"]
            exact = [k for k, b in source.items() if raw in b]
            normal = [k for k, b in src_norm.items() if contains(text, b)]
            flags.append(
                dict(
                    id=uid,
                    panel=p,
                    category=cat,
                    question=raw,
                    title=meta[d]["title"],
                    file=d,
                    exactInAny=bool(exact),
                    exactInTarget=d in exact,
                    normInAny=bool(normal),
                    normInTarget=d in normal,
                    normEqualsTitle=text == title,
                    queryInTargetTitle=contains(text, title),
                    titleInQuery=contains(title, text),
                    targetUniqueTitleClue=bool({w for w in terms(raw) if term_counts[w] == 1} & title_terms[d]),
                    repeatedInDistractor=bool(set(normal) - {d}),
                    compactSourceFile=original["predictedFile"],
                )
            )
            ranks = {k: positions(title_runs[uid][k], title) for k in ("localTitles", "allTitles")}
            for mode, group in results.items():
                for a in ("hybrid", "bm25WithTitle", "bm25Body"):
                    ranks[mode + "/" + a] = positions(group[uid][a], d)
            for a, r in ranks.items():
                metrics.append(dict(id=uid, panel=p, category=cat, method=a, rank=r))
            if (
                "expanded" in results
                and results["expanded"][uid]["hybrid"][0] != d
                and results["original"][uid]["hybrid"][0] == d
            ):
                k = results["expanded"][uid]["hybrid"][0]
                examples.append(dict(panel=p, id=uid, question=raw, target=meta[d]["title"], picked=k))
    complete = len(size) == 4
    mode = "readout" if complete else "source-readout"
    masks = {
        "all": lambda r: True,
        "A": lambda r: r["panel"] == "A",
        "B": lambda r: r["panel"] == "B",
        "article-null": lambda r: r["category"] == "null",
    }
    counts = []
    for group, pred in masks.items():
        for name in sorted({r["method"] for r in metrics}):
            a = [r for r in metrics if pred(r) and r["method"] == name]
            counts.append(
                [
                    group,
                    name,
                    len(a),
                    sum(r["rank"] == 1 for r in a),
                    sum(r["rank"] is not None and r["rank"] <= 5 for r in a),
                ]
            )
    source_stats = []
    for scope in ("library", "selected"):
        for arm in ("blocks", "shiftedBlocks", "fixed500", "nearby"):
            pairs = []
            for panel in ("A", "B", "all"):
                o = outcomes["panels"][panel][scope + "/" + arm + "/900"]
                pairs.append(f"{o['long'][0]}/{o['long'][1]}, {o['short'][0]}/{o['short'][1]}")
            source_stats.append([scope, arm, *pairs])
    keys = [
        "exactInAny",
        "exactInTarget",
        "normInAny",
        "normInTarget",
        "normEqualsTitle",
        "queryInTargetTitle",
        "titleInQuery",
        "targetUniqueTitleClue",
        "repeatedInDistractor",
    ]
    flag_counts = {k: sum(r[k] for r in flags) for k in keys}
    md = [
        "# Which article did the reader select?",
        "The original global fine-passage selector returned the designated article first for all 128 questions, "
        "including 16 whose annotators could not find an answer. The benchmark starts from Google search queries "
        "paired with Wikipedia landing pages. The 64 additional articles per original library were sampled in "
        "stable hash order from the same source shard. Selection preserved distinct titles and did not intentionally "
        "match the user’s topic. Document identity and answerability are different measurements.",
        f"All {sum(map(len, origins.values()))} original files reproduce byte-for-byte from the publisher’s "
        "article tokens. Their file names consist of a constant prefix and an 18-character content digest. "
        "The retriever appends the original page title when indexing every fine passage. Its first lookup ranks every "
        "file from the unaltered question text. A separate map containing the publisher’s file identity is used only "
        "for the supplied-file arm. The stored first-file prediction is made before that map is consulted.",
        f"The exact typed query occurred somewhere in its original library on {flag_counts['exactInAny']}/128 "
        f"questions and in its target article on {flag_counts['exactInTarget']}/128. Removing punctuation and case "
        f"yielded {flag_counts['normInTarget']}/128 in the target page, including {flag_counts['normEqualsTitle']} "
        f"matching an entire title. The normalized target title appeared inside {flag_counts['titleInQuery']} "
        f"queries. In {flag_counts['targetUniqueTitleClue']}/128 questions, at least one non-stopword from the query "
        "occurred in the target title and in no other title in that library.",
        "## Complete source and short spans at 900 tokens",
        "Each entry lists the number of complete human long-evidence passages, then the number of questions with all "
        "short-answer spans from at least one accepted annotation.",
        table(["Scope", "Reader", "Panel A long, short", "Panel B long, short", "Both long, short"], source_stats),
        "## Does harder competition change file routing?",
        f"The wider title-only catalogue contains {catalog['distinctTitles']:,} distinct normalized article titles "
        "from the two official shards. BM25 receives the same query in both the original and broader title catalogue. "
        "A second test injects the three highest-scoring other titles per question as real, full articles. All "
        "questions within each panel share the resulting expanded library. Human labels enter only after retrieval.",
        table(
            ["Group", "Selector", "Questions", "Designated file first", "Designated file in first five"],
            [r for r in counts if r[0] in ("all", "article-null")],
        ),
    ]
    if size:
        index = {(r["id"], r["method"]): r["rank"] for r in metrics}
        illustrative = []
        for cat in ("short", "null"):
            items = sorted(
                (
                    f
                    for f in flags
                    if f["category"] == cat
                    and (index.get((f["id"], "localTitles")) or 999) > 5
                    and index.get((f["id"], "original/bm25Body")) == 1
                ),
                key=lambda f: f["id"],
            )
            if items:
                f = items[0]
                illustrative.append([cat, len(items), f["question"], f["title"]])
        md += [
            "Body text also resolves topics that the title search misses. The examples use the first stable "
            "question ID in each group where the target fell outside the five best title matches and "
            "ranked first with keywords from the original passage text.",
            table(["Article label", "Matching questions", "Example question", "Designated article"], illustrative),
        ]
        md += [
            table(
                [
                    "Panel",
                    "Library",
                    "Files",
                    "Fine passages",
                    "Newly embedded",
                    "FTS MB",
                    "Vector MB",
                    "Local build seconds",
                    "Median hybrid-search ms",
                ],
                [
                    [
                        r["panel"],
                        r["mode"],
                        r["documents"],
                        r["chunks"],
                        r["newVectors"],
                        round(r["fts"] / 1e6, 2),
                        round(r["vectors"] / 1e6, 2),
                        round(r["seconds"], 1),
                        round(r["medianQueryMs"], 2),
                    ]
                    for r in size
                ],
            )
        ]
    if complete:
        err = sorted(examples, key=lambda r: r["id"])
        if err:
            expanded_files = {p: study.read(audit.OUT / (p + "-expanded.json"))["files"] for p in "AB"}
            md += [
                "## Changes in selected file",
                table(
                    ["Question", "Designated article", "Expanded reader’s first article"],
                    [[r["question"], r["target"], expanded_files[r["panel"]][r["picked"]]["title"]] for r in err[:5]],
                ),
            ]
    md += [
        "The page-identity metric accepts one normalized original title. Another page can answer a user’s question. "
        "The published null label applies to the designated historical page. No generated answers were used. The "
        "original two-panel native threshold was not reached, so the reserved answer trial used zero native sessions."
    ]
    study.qc.save(
        audit.OUT / (mode + ".json"),
        dict(
            canonicalVerified=sum(map(len, origins.values())),
            flags=flags,
            flagCounts=flag_counts,
            fileRanks=metrics,
            summary=counts,
            cost=size,
            expandedChanges=examples,
            sourceResults=source_stats,
        ),
    )
    (audit.OUT / (mode + ".md")).write_text("\n\n".join(md) + "\n")
    print(mode, flag_counts, flush=True)


if __name__ == "__main__":
    report()
