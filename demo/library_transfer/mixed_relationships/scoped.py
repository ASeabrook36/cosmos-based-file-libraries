"""Replay the unchanged mixed reader in one supplied original document, or a table and its actual cell links."""

import argparse
import gzip
import json
import random
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import prepare, reader, serving
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from . import search


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def seal():
    before = {p: search.ROOT / p / "whole-library" / "complete.json" for p in "AB"}
    assert all(v.is_file() for v in before.values()), "Wait for both completed original whole-library runs"
    study.write_once(
        search.ROOT / "scoped-reader-lock.json",
        dict(
            whole={p: study.filehash(v) for p, v in before.items()},
            wholeReader=study.filehash(search.ROOT / "reader-lock.json"),
            adapter=study.filehash(Path(__file__)),
            givenScopes={p: study.filehash(search.ROOT / p / "scope.json") for p in "AB"},
            methods=list(search.METHODS),
            budgets=[900, 1900],
            policy="Give every arm the identical supplied original. For a selected table add only source-declared "
            "row-cell linked texts. For a selected ordinary original add only its exact revision.",
        ),
    )


def source_projection(lib):
    return dict(
        texts={k: v.text for k, v in lib.sources.items()}, origins=lib.origins, titles=lib.titles, tables=lib.tables
    )


def permitted(scope, lib, by_table):
    doc = scope["sourceDocument"]
    if scope["sourceTable"] is None:
        assert scope["originalScope"] == "supplied_document" and doc in lib.sources
        return {doc}
    table = scope["sourceTable"]
    assert scope["originalScope"] == "supplied_table_and_its_links" and lib.tables[table]["doc"] == doc
    docs = {doc, *by_table[doc]}
    assert docs <= lib.allowed[table]
    return docs


def verify(view, lib, allow, cap):
    for d, a, b in view["ranges"]:
        assert d in allow and 0 <= a < b <= len(lib.sources[d].text)
    text = "\n\n".join(lib.card(reader.Span(*r)) for r in view["ranges"])
    assert prepare.sha(text) == view["sha256"] and tokens(text) == view["tokens"] <= cap


def run(panel):
    seal()
    base = search.ROOT / panel
    whole = base / "whole-library"
    original = study.read(whole / "complete.json")
    assert study.filehash(whole / "sources.json.gz") == original["source"]
    public = study.read(base / "questions.json")
    scopes = {r["id"]: r for r in study.read(base / "scope.json")}
    assert set(scopes) == {r["id"] for r in public} == set(original["questions"])
    dest = base / "scoped"
    dest.mkdir(exist_ok=True)
    lib = search.library(base)
    parity = source_projection(lib)
    assert json.loads(json.dumps(parity)) == load(whole / "sources.json.gz")
    reader.store(dest / "sources.json.gz", parity)
    assert study.filehash(dest / "sources.json.gz") == original["source"]
    shared = {k: study.filehash(base / k) for k in ("questions.json", "library.json", "scope.json")}
    study.write_once(
        dest / "inputs.json",
        dict(
            **shared,
            scope="supplied original with its declared row-cell links",
            reader=study.filehash(search.ROOT / "scoped-reader-lock.json"),
            whole=study.filehash(whole / "complete.json"),
        ),
    )
    by_table = defaultdict(set)
    for row, passage in lib.edges:
        by_table[lib.parts[row][0].document].add(lib.parts[passage][0].document)
    allowed = {qid: permitted(s, lib, by_table) for qid, s in scopes.items()}
    study.write_once(dest / "scope-documents.json", {qid: sorted(v) for qid, v in allowed.items()})
    guard = []
    with DenseEncoder(prepare.DATA / f"mixed-relationship-index-{panel}.sqlite") as enc:
        for item in public:
            qid = item["id"]
            question = item["question"]
            slug = prepare.sha(qid)[:20]
            existing = whole / (slug + ".json.gz")
            assert study.filehash(existing) == original["questions"][qid]
            target = dest / (slug + ".json.gz")
            tpath = dest / (slug + ".time.json.gz")
            build_path = dest / (slug + ".index.json")
            docs = allowed[qid]
            if not (target.exists() and tpath.exists() and build_path.exists()):
                prev = enc.inferred
                opened = perf_counter()
                ix = serving.Search(lib, enc, scope=docs)
                took = perf_counter() - opened
                assert enc.inferred == prev, "Scoped indexes must reuse the exact vectors in the whole-library run"
                try:
                    views = {}
                    timings = []
                    methods = list(search.METHODS)
                    random.Random(prepare.sha("order/" + qid)).shuffle(methods)
                    for method in methods:
                        for cap in (900, 1900):
                            packet, timing = ix.retrieve(question, method, cap)
                            verify(packet, lib, docs, cap)
                            views[f"{method}/{cap}"] = dict(**packet, route=timing["route"], reason=timing["reason"])
                            timings.append(dict(id=qid, method=method, cap=cap, **timing))
                    reader.store(target, dict(id=qid, views=views))
                    if not tpath.exists():
                        reader.store(tpath, timings)
                    if not build_path.exists():
                        study.write_once(
                            build_path,
                            dict(
                                documents=len(docs),
                                edges=len(ix.links["linked"]),
                                edgeBytes=ix.links["linked"].nbytes,
                                representations=ix.build,
                                seconds=took,
                            ),
                        )
                finally:
                    ix.close()
            result = load(target)
            assert result["id"] == qid and len(result["views"]) == len(search.METHODS) * 2
            for cap in (900, 1900):
                all_views = result["views"]
                for m in search.METHODS:
                    verify(all_views[f"{m}/{cap}"], lib, docs, cap)
                linked = all_views[f"guarded/{cap}"]
                flat = all_views[f"flat/{cap}"]
                if linked["route"] == "flat":
                    assert linked["sha256"] == flat["sha256"] and linked["ranges"] == flat["ranges"]
                if scopes[qid]["sourceTable"] is None:
                    assert linked["route"] == "flat" and not all_views[f"linked/{cap}"]["ranges"]
                    assert all_views[f"independent/{cap}"]["sha256"] == flat["sha256"]
            guard.append((qid, study.filehash(target)))
    study.write_once(dest / "complete.json", dict(questions=dict(guard), source=original["source"]))
    print(panel, len(guard), "scoped questions with verified original source parity", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("A", "B"))
    run(p.parse_args().panel)
