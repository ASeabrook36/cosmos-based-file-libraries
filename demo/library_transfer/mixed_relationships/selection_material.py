"""Materialize complete selected source surfaces and strongly separated neutral questions before gold assembly."""

import gzip
from collections import defaultdict

import pyarrow.parquet as pq

from demo.library_transfer.natural_questions.prepare import project

from . import selection_common as c
from . import selection_prose as prose


def qid(namespace, upstream):
    return "q" + c.order("q/" + namespace, upstream)[:18]


def docid(namespace, upstream):
    return "d" + c.order("d/" + namespace, upstream)[:18]


def store(p, b):
    if p.exists():
        assert p.read_bytes() == b, p
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)


def nq_rows(records, *, with_annotations=False):
    columns = ["id", "document", "question"]
    if with_annotations:
        columns.append("annotations")
    grouped = defaultdict(dict)
    for r in records:
        grouped[r["file"]][r["index"]] = r["upstream"]
    found = {}
    for filename, w in grouped.items():
        offset = 0
        src = pq.ParquetFile(c.DATA / filename)
        for g in range(src.num_row_groups):
            n = src.metadata.row_group(g).num_rows
            indices = [i for i in w if offset <= i < offset + n]
            if indices:
                table = src.read_row_group(g, columns=columns)
                for i in indices:
                    z = table.slice(i - offset, 1).to_pylist()[0]
                    assert z["id"] == w[i]
                    found[z["id"]] = z
            offset += n
    return found


def material():
    links = c.read(c.OUT / "table-selection.json")["groups"]
    selected = c.read(c.OUT / "prose-selection.json")["groups"]
    challenge = c.read(c.OUT / "interference-selection.json")["groups"]
    nq = nq_rows([r for rs in challenge.values() for r in rs])
    prior_nq = {
        v["htmlSHA256"] for p in "AB" for v in c.read(c.R / "natural-questions" / p / "documents.json").values()
    }
    hist = c.history()
    complete = {d["upstream"]: d for g in ("fiction", "government", "research", "finance") for d in prose.docs(g)}
    for p in "AB":
        dest = c.OUT / p
        tables = []
        docs = []
        questions = []
        scopes = []
        record = []
        alias = {}

        def addq(ns, uid, q, doc, tab, cohort, questions=questions, scopes=scopes):
            key = qid(ns, uid)
            questions.append(dict(id=key, question=q))
            scopes.append(
                dict(
                    id=key,
                    sourceDocument=doc,
                    sourceTable=tab,
                    originalScope="supplied_table_and_its_links" if tab else "supplied_document",
                    namespace=ns,
                    cohort=cohort,
                )
            )

        def adddoc(ns, uid, title, txt, raw, dest=dest, docs=docs, record=record):
            name = docid(ns, uid)
            path = "documents/" + name + ".txt"
            store(dest / path, txt.encode())
            docs.append(dict(document=name, title=title, path=path, sha256=c.digest(txt), namespace=ns))
            record.append(dict(namespace=ns, upstream=uid, document=name, sha256=c.digest(txt), **raw))
            return name

        for r in links[p]:
            t = {k: r[k] for k in ("table", "title", "tableBlob", "passageBlob")}
            tables.append(t)
            for k in ("tableBlob", "passageBlob"):
                b = (c.DATA / "hybridqa-corpus" / (r[k] + ".json")).read_bytes()
                assert c.blob(b) == r[k]
                store(c.OUT / "blobs" / (r[k] + ".json"), b)
            doc = "table-" + c.digest(r["table"])[:12]
            if r["role"] == "question":
                addq("hybridqa", r["id"], r["question"], doc, r["table"], "linked")
            record.append(
                dict(
                    namespace="hybridqa",
                    upstream=r["table"],
                    document=doc,
                    role=r["role"],
                    tableBlob=t["tableBlob"],
                    passageBlob=t["passageBlob"],
                    priorIncidentalDestinations=r["overlapWithEarlierTableTargets"],
                )
            )
        for r in selected[p]:
            d = complete[r["upstream"]]
            txt = prose.material(d)
            assert c.digest(txt) == r["bodySHA256"]
            ns = r["namespace"]
            doc = adddoc(ns, r["upstream"], r["title"], txt, dict(role=r["role"], split=r["split"]))
            if r["role"] == "question":
                addq(ns, r["q"]["upstreamQuestion"], r["q"]["question"], doc, None, "ordinary")
        for r in challenge[p]:
            z = nq[r["upstream"]]
            src = z["document"]
            txt, pos, _ = project(src["tokens"])
            raw = src["html"].encode()
            # Retain the full original HTML as a separate revision from each linked article excerpt.
            assert src["html"]
            name = docid(r["namespace"], r["upstream"])
            gz = "raw/" + name + ".html.gz"
            store(dest / gz, gzip.compress(raw, mtime=0))
            doc = adddoc(
                r["namespace"],
                r["upstream"],
                r["title"],
                txt,
                dict(
                    role="question",
                    rawHTML=gz,
                    htmlSHA256=c.digest(raw),
                    canonicalURL=src["url"],
                    distinctFromHistoricalNQ=c.digest(raw) not in prior_nq,
                    titleInHistoricalMetadata=c.title(src["title"]) in set(hist["titles"]),
                ),
            )
            addq(r["namespace"], r["upstream"], r["question"], doc, None, "same_subject_revision")
            alias[doc] = [
                k
                for t in tables
                for k in c.read(c.DATA / "hybridqa-corpus" / (t["passageBlob"] + ".json"))
                if c.title(k) == r["matchingNormalizedTitle"]
            ]
            assert alias[doc]
        for name, rs in [
            (
                "library",
                dict(
                    version=1,
                    blobDirectory="../blobs",
                    linkedTables=sorted(tables, key=lambda z: c.order("libtable", z["table"])),
                    documents=sorted(docs, key=lambda z: z["document"]),
                ),
            ),
            ("questions", sorted(questions, key=lambda z: c.order("shuffle", z["id"]))),
            ("scope", sorted(scopes, key=lambda z: z["id"])),
            ("provenance", record),
            (
                "history-overlap",
                dict(
                    graphHistory=sorted({k for r in links[p] for k in r["overlapWithEarlierTableTargets"]}),
                    alternateRevisionLabels={k: sorted(set(v)) for k, v in alias.items()},
                ),
            ),
        ]:
            c.write(dest / (name + ".json"), rs)
        print(p, len(tables), len(docs), len(questions), flush=True)
    sources = [
        c.DATA / f
        for f in (
            "quality-dev.jsonl",
            "tatqa.json",
            "d2-doc.json",
            "d2-validation.json",
            "qasper.tgz",
            "hybridqa-dev.json",
            "hybridqa-release-tree.json",
            "hybridqa-source-tree.json",
            "nq-official-manifest.json",
            "nq-official-00000.parquet",
            "nq-official-00001.parquet",
            "SQuAD.json",
        )
    ]
    c.write(
        c.OUT / "source-lock.json",
        dict(
            inputs={f.name: c.digest(f.read_bytes()) for f in sources},
            core={
                str(f.relative_to(c.OUT)): c.digest(f.read_bytes())
                for k in "AB"
                for f in sorted((c.OUT / k).rglob("*"))
                if f.is_file()
                and (
                    f.parent.name in {"raw", "documents"}
                    or f.parent == c.OUT / k
                    and f.name
                    in {"library.json", "questions.json", "scope.json", "provenance.json", "history-overlap.json"}
                )
            },
            selection={
                k: c.digest((c.OUT / k).read_bytes())
                for k in (
                    "interference-selection.json",
                    "prose-selection.json",
                    "selection-history.json",
                    "table-selection.json",
                )
            },
            blobs={f.name: c.digest(f.read_bytes()) for f in sorted((c.OUT / "blobs").glob("*.json"))},
        ),
    )


if __name__ == "__main__":
    material()
