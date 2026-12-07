"""Independent original and hard-negative file routing using question text and published source only."""

import argparse
import hashlib
import sqlite3
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, terms

from . import prepare

OUT = prepare.OUT / "scope-audit"
EXTRA = prepare.DATA / "nq-scope-audit-extras"
SHARDS = ("00000", "00001")


def shard(n):
    return prepare.DATA / f"nq-official-{n}.parquet"


def catalog():
    out = {}
    for n in SHARDS:
        tab = pq.ParquetFile(shard(n)).read(columns=["document.title"]).to_pylist()
        for i, row in enumerate(tab):
            title = row["document"]["title"]
            key = prepare.norm(title)
            if key and key not in out:
                out[key] = (n, i, title)
    return out


class Lexical:
    def __init__(self, texts):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE item USING fts5(body, tokenize='porter unicode61')")
        self.db.executemany("INSERT INTO item(rowid,body) VALUES (?,?)", enumerate(texts, 1))
        self.db.commit()

    def rank(self, q):
        words = terms(q)[:64]
        if not words:
            return []
        exp = " OR ".join('"' + w + '"' for w in words)
        return [
            i - 1
            for (i,) in self.db.execute("SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (exp,))
        ]


def question_ranking(index, keys, query):
    return list(dict.fromkeys(keys[i] for i in index.rank(query)))


def prep():
    OUT.mkdir(exist_ok=True)
    meta = catalog()
    keys = sorted(meta)
    all_index = Lexical([meta[k][2] for k in keys])
    chosen = set()
    for panel in "AB":
        root = prepare.OUT / panel
        base = {prepare.norm(v["title"]): v["title"] for v in study.read(root / "documents.json").values()}
        qs = study.read(root / "questions.json")
        original = sorted(base)
        assert len(original) == 128 and set(original) <= set(keys)
        local_index = Lexical([base[k] for k in original])
        rows = []
        for q in qs:
            ranked = question_ranking(all_index, keys, q["question"])
            picks = [k for k in ranked if k not in base][:3]
            chosen.update(picks)
            rows.append(
                dict(
                    id=q["id"],
                    query=q["question"],
                    localTitles=question_ranking(local_index, original, q["question"]),
                    allTitles=ranked,
                    extra=picks,
                )
            )
        study.write_once(OUT / (panel + "-title-orders.json"), rows)
        local_index.db.close()
    all_index.db.close()
    EXTRA.mkdir(exist_ok=True)
    mapping = {}
    for n in SHARDS:
        needed = {i: (k, title) for k in chosen for split, i, title in [meta[k]] if split == n}
        source = pq.ParquetFile(shard(n))
        base = 0
        for batch in source.iter_batches(batch_size=12, columns=["document.title", "document.tokens"]):
            rows = sorted(i - base for i in needed if base <= i < base + batch.num_rows)
            for i in rows:
                doc = batch.slice(i, 1).to_pylist()[0]["document"]
                k, title = needed[base + i]
                assert doc["title"] == title
                txt, _, _ = prepare.project(doc["tokens"])
                sig = prepare.h(txt)
                name = "extra-" + sig[:18] + ".md"
                path = EXTRA / name
                if not path.exists():
                    path.write_text(txt)
                assert study.filehash(path) == sig
                mapping[k] = dict(file=name, title=title, shard=n, row=base + i, sha256=sig)
            base += batch.num_rows
    assert set(mapping) == chosen
    study.write_once(OUT / "extra-documents.json", mapping)
    study.write_once(
        OUT / "catalogue.json",
        dict(
            distinctTitles=len(keys),
            shards={n: study.filehash(shard(n)) for n in SHARDS},
            originalSource=study.filehash(prepare.OUT / "source-lock.json"),
            code=study.filehash(Path(__file__)),
            protocol=study.filehash(Path(__file__).with_name("scope-audit.md")),
        ),
    )
    print("Original catalogue", len(keys), "full outside articles", len(mapping), flush=True)


def prime(encoder, staging, texts):
    # Reuse original vectors by exact encoder and text digest without writing to any frozen cache.
    digests = list(dict.fromkeys(hashlib.sha256(encoder.key + t.encode()).digest() for t in texts))
    for db in staging:
        for i in range(0, len(digests), 350):
            d = digests[i : i + 350]
            params = ",".join("?" for _ in d)
            pairs = db.execute(f"SELECT digest,embedding FROM vectors WHERE digest IN ({params})", d).fetchall()
            encoder.cache.executemany("INSERT OR IGNORE INTO vectors VALUES (?,?)", pairs)
    encoder.cache.commit()


def unique_top(ranks, keys, limit=15):
    seen = []
    for i in ranks:
        k = keys[i]
        if k not in seen:
            seen.append(k)
            if len(seen) == limit:
                break
    return seen


def run(panel):
    root = prepare.OUT / panel
    meta = study.read(root / "documents.json")
    qs = study.read(root / "questions.json")
    picks = study.read(OUT / (panel + "-title-orders.json"))
    assert [q["question"] for q in qs] == [r["query"] for r in picks]
    others = study.read(OUT / "extra-documents.json")
    extra_keys = {k for r in picks for k in r["extra"]}
    docs = {d: (m["title"], root / "corpus" / d, m["textSHA256"]) for d, m in meta.items()}
    additions = {m["file"]: (m["title"], EXTRA / m["file"], m["sha256"]) for k in extra_keys for m in [others[k]]}
    assert len(additions) == len(extra_keys) and not docs.keys() & additions.keys()
    common = [sqlite3.connect(f"file:{prepare.DATA / f'nq-vector-{p}.sqlite'}?mode=ro", uri=True) for p in "AB"]
    with DenseEncoder(prepare.DATA / f"nq-scope-audit-{panel}.sqlite") as enc:
        for label, members in (("original", docs), ("expanded", {**docs, **additions})):
            dest = OUT / (panel + "-" + label + ".json")
            if dest.is_file():
                continue
            rows = []
            bodies = []
            titles = []
            ids = []
            start = perf_counter()
            for d, (title, f, sig) in sorted(members.items()):
                assert study.filehash(f) == sig
                s = Source(f.read_text())
                win = s.windows(190, 20)
                bodies.extend(s.text[n.lo : n.hi] for n in win)
                titles.extend(title for _ in win)
                ids.extend(d for _ in win)
            text = [title + "\n" + v for title, v in zip(titles, bodies, strict=True)]
            prime(enc, common, text)
            prior_inf = enc.inferred
            ix = Hybrid(text, enc)
            ix.db.commit()
            with_title = Lexical(text)
            without_title = Lexical(bodies)
            build = perf_counter() - start
            newly_embedded = enc.inferred - prior_inf
            for q in qs:
                start = perf_counter()
                v = enc.encode([q["question"]], cache=False)[0]
                ranks = np.argsort(-ix.scores(q["question"], v), kind="stable")
                ranked = unique_top(ranks, ids)
                elapsed = (perf_counter() - start) * 1000
                rows.append(
                    dict(
                        id=q["id"],
                        hybrid=ranked,
                        hybridMs=elapsed,
                        bm25WithTitle=unique_top(with_title.rank(q["question"]), ids),
                        bm25Body=unique_top(without_title.rank(q["question"]), ids),
                    )
                )
            res = dict(
                panel=panel,
                library=label,
                documents=len(members),
                finePassages=len(ids),
                buildSeconds=build,
                newlyInferredPassages=newly_embedded,
                sourceBytes=sum(f.stat().st_size for _, f, _ in members.values()),
                indexFtsBytes=len(ix.db.serialize()),
                indexVectorBytes=ix.vectors.nbytes,
                files={d: dict(title=title, sha256=h) for d, (title, _, h) in members.items()},
                rows=rows,
            )
            study.write_once(dest, res)
            ix.db.close()
            with_title.db.close()
            without_title.db.close()
            print(panel, label, len(members), len(ids), newly_embedded, round(build, 1), "seconds", flush=True)
    for db in common:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("prepare", "A", "B"))
    action = p.parse_args().action
    prep() if action == "prepare" else run(action)
