"""Rerank a common full-library candidate union and return verifiable original source ranges."""

import argparse
import hashlib
import itertools
import json
import os
import re
import sqlite3
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from demo.library_transfer.conversation.index import BLOBS, RAG, line_key, verify
from demo.library_transfer.raw_controls.engine import reciprocal
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import terms

DOMAIN = {"ibmcloud": "cloud", "clapnq": "clapnq", "fiqa": "fiqa", "govt": "govt"}


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    if path.exists() and path.read_bytes() != raw:
        raise ValueError(f"Different sealed content at {path}")
    path.write_bytes(raw)


def key(domain, history):
    return domain, tuple((turn["speaker"], turn["text"]) for turn in history)


def upstream(path):
    verify(path, RAG)
    mapping = {}
    for line in path.read_text().splitlines():
        task = json.loads(line)
        domain = DOMAIN[task["Collection"].split("-")[2]]
        k = key(domain, task["input"])
        value = tuple((c["document_id"], c["text"].removeprefix(c.get("title", "") + "\n")) for c in task["contexts"])
        if k in mapping and mapping[k] != value:
            raise ValueError("Non-unique public task identity")
        mapping[k] = value
    return mapping


def ask(q):
    history = "\n".join(("User" if t["speaker"] == "user" else "Assistant") + ": " + t["text"] for t in q["history"])
    return (
        "Conversation so far (use it to interpret the request; ground factual claims in the supplied sources).\n"
        + history
        + "\n\nCurrent user question\n"
        + q["question"]
    )


def squash(q):
    previous = [t["text"] for t in q["history"] if t["speaker"] == "user"]
    return q["question"] + ("\n" + previous[-1][:400] if previous else "")


class Collection:
    def __init__(self, db, domain):
        if domain not in BLOBS:
            raise ValueError(domain)
        self.db, self.domain = db, domain

    def lexical(self, query):
        words = terms(query)[:42]
        if not words:
            return []
        expr = " OR ".join('"' + w + '"' for w in words)
        table = "fts_" + self.domain
        return [
            row[0]
            for row in self.db.execute(
                f"SELECT rowid FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table},1.5,1.0),rowid LIMIT 10",
                (expr,),
            )
        ]

    def original_span(self, address, published_text):
        """Release offsets refer to normalized passages; resolve by exact non-whitespace text."""
        ident, _, _ = address.rsplit("-", 2)
        body = self.db.execute("SELECT body FROM docs WHERE domain=? AND id=?", (self.domain, ident)).fetchone()[0]
        wanted = "".join(published_text.split())
        compact = "".join(body.split())
        start = compact.find(wanted)
        if not wanted or start < 0 or compact.find(wanted, start + 1) >= 0:
            raise ValueError(f"Published text does not resolve uniquely in {address}")
        end = start + len(wanted)
        chars = 0
        lo = None
        for word in re.finditer(r"\S+", body):
            next_char = chars + len(word[0])
            if lo is None and start < next_char:
                lo = word.start() + start - chars
            if end <= next_char:
                hi = word.start() + end - chars
                assert lo is not None and "".join(body[lo:hi].split()) == wanted
                return ident, lo, hi
            chars = next_char
        raise ValueError("Missing end of verified source span")

    def touching(self, ident, lo, hi):
        return [
            r[0]
            for r in self.db.execute(
                "SELECT rowid FROM chunks WHERE domain=? AND id=? AND start < ? AND end > ? ORDER BY start",
                (self.domain, ident, hi, lo),
            )
        ]

    def context(self, row):
        ident, a, b, parent, ordinal = self.db.execute(
            """
            SELECT c.id,c.start,c.end,d.parent,d.ordinal FROM chunks c JOIN docs d ON d.domain=c.domain AND d.id=c.id
            WHERE c.rowid=?""",
            (row,),
        ).fetchone()
        before = self.db.execute(
            "SELECT rowid FROM chunks WHERE domain=? AND id=? AND start<? ORDER BY start DESC LIMIT 1",
            (self.domain, ident, a),
        ).fetchone()
        after = self.db.execute(
            "SELECT rowid FROM chunks WHERE domain=? AND id=? AND start>? ORDER BY start LIMIT 1",
            (self.domain, ident, a),
        ).fetchone()
        if self.domain == "clapnq":
            if not before:
                before = self.db.execute(
                    """SELECT c.rowid FROM docs d JOIN chunks c ON d.id=c.id AND d.domain=c.domain
                    WHERE d.domain=? AND d.parent=? AND d.ordinal<? ORDER BY d.ordinal DESC,c.start DESC LIMIT 1""",
                    (self.domain, parent, ordinal),
                ).fetchone()
            if not after:
                after = self.db.execute(
                    """SELECT c.rowid FROM docs d JOIN chunks c ON d.id=c.id AND d.domain=c.domain
                    WHERE d.domain=? AND d.parent=? AND d.ordinal>? ORDER BY d.ordinal,c.start LIMIT 1""",
                    (self.domain, parent, ordinal),
                ).fetchone()
        return [r[0] if r else None for r in (before, after)]

    def project(self, row, corpus, manifest):
        ident, a, b, title, body = self.db.execute(
            """SELECT c.id,c.start,c.end,d.title,d.body
            FROM chunks c JOIN docs d ON d.domain=c.domain AND d.id=c.id WHERE c.rowid=?""",
            (row,),
        ).fetchone()
        body = body[a:b]
        loc = f"{self.domain}/{ident}/{a}-{b}"
        name = "p" + hashlib.sha256(loc.encode()).hexdigest()[:11] + ".md"
        heading = ("# " + title.replace("\n", " ") + "\n\n") if title else ""
        text = (heading + body).encode()
        path = corpus / name
        if path.exists() and path.read_bytes() != text:
            raise ValueError(name)
        if not path.exists():
            path.write_bytes(text)
        manifest[name] = dict(
            domain=self.domain,
            record=ident,
            start=a,
            end=b,
            title=title,
            originalSliceSHA256=hashlib.sha256(body.encode()).hexdigest(),
        )
        return name


def short_heading(s):
    s = s.strip()
    return (
        1 <= len(s.split()) <= 12
        and 3 <= len(s) <= 95
        and (s.endswith((":", "?")) or (s[0].isupper() and s[-1].isalnum() and not re.search(r"[,;|=<>]", s)))
    )


def views(q, published, collection, enc, permanent, manifest):
    started = time.perf_counter()
    query = squash(q)
    seed_prior = {}
    official = []
    for i, (address, excerpt) in enumerate(published):
        ident, lo, hi = collection.original_span(address, excerpt)
        matched = collection.touching(ident, int(lo), int(hi))
        if not matched:
            raise ValueError(f"Unresolvable published passage {address}")
        for row in matched:
            seed_prior[row] = max(seed_prior.get(row, 0), 12 / (12 + i))
        official.append((ident, int(lo), int(hi), matched))
    for i, row in enumerate(collection.lexical(query)):
        seed_prior[row] = max(seed_prior.get(row, 0), 0.65 * 12 / (12 + i))
    neighbors = {s: collection.context(s) for s in seed_prior}
    pool = sorted(set(seed_prior) | {n for v in neighbors.values() for n in v if n is not None})
    common = {s for (s,) in collection.db.execute("SELECT line FROM common WHERE domain=?", (q["domain"],))}
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        names = {r: collection.project(r, permanent, manifest) for r in pool}
        for name in names.values():
            os.link(permanent / name, folder / name)
        e = Engine(folder, enc)
        try:
            vec = enc.encode([query])[0]
            raw = e.flat_index.scores(query, vec)
            priors = {names[k]: v for k, v in seed_prior.items()}
            score = 0.60 * reciprocal(raw) + 0.40 * np.array([priors.get(u.doc, 0) for u in e.flat])
            ranks = np.argsort(-score, kind="stable")
            blocks = {names[r]: [names.get(n) for n in neighbors.get(r, (None, None))] for r in pool}
            atoms = e.atoms
            wordset = set(terms(q["question"]))
            repeated = {
                i for i, a in enumerate(atoms) if line_key(a.text) in common and not (set(terms(a.text)) & wordset)
            }

            # Source metadata titles are available identically to every reader.
            def adjacent(u):
                p, n = blocks[u.doc]
                ids = e.by_doc[u.doc]
                back = e.by_doc[p] if p else []
                fwd = e.by_doc[n] if n else []
                joined = back + ids + fwd
                lo, hi = joined.index(u.keys[0]), joined.index(u.keys[-1])
                return joined[max(0, lo - 2) : hi + 3]

            exact = []
            for _ident, lo, hi, rows in official:
                group = []
                for r in rows:
                    name = names[r]
                    metadata = manifest[name]
                    first = 3 if metadata["title"] else 1
                    lines = (folder / name).read_bytes().decode().splitlines(keepends=True)
                    offsets = {}
                    pos = metadata["start"]
                    for idx, line in enumerate(lines[first - 1 :], first):
                        offsets[idx] = pos
                        pos += len(line)
                    for k in e.by_doc[name]:
                        a = atoms[k]
                        if a.line < first:
                            group.append(k)
                            continue
                        offset = offsets[a.line]
                        left, right = max(a.a, lo - offset), min(a.b, hi - offset)
                        if right <= left:
                            continue
                        if (left, right) == (a.a, a.b):
                            group.append(k)
                        else:
                            clipped = replace(a, a=left, b=right, text=a.text[left - a.a : right - a.a])
                            group.append(len(atoms))
                            atoms.append(clipped)
                exact.append(group)
            anchors = [e.flat[i] for i in ranks]
            flat = [list(u.keys) for u in anchors]
            nearby = [adjacent(u) for u in anchors]
            structured = []
            for u, group in zip(anchors, nearby, strict=True):
                filtered = [k for k in group if k not in repeated]
                p = blocks[u.doc][0]
                candidates = (e.by_doc[p] if p else []) + e.by_doc[u.doc]
                prior = candidates[: candidates.index(u.keys[0])]
                heading = next(
                    (
                        k
                        for k in reversed(prior[-16:])
                        if k not in repeated and not atoms[k].head and short_heading(atoms[k].text)
                    ),
                    None,
                )
                if heading is not None and heading not in filtered:
                    filtered.insert(0, heading)
                structured.append(filtered)
            groups = dict(publisher=exact, flat=flat, nearby=nearby, structure=structured)
            result = {
                arm: e._pack(
                    (list(run) for g in all_groups for _, run in itertools.groupby(g, key=lambda k: atoms[k].doc)), 900
                )
                for arm, all_groups in groups.items()
            }
            return result, dict(
                candidateBlocks=len(pool),
                publishedBlocks=sum(len(x[-1]) for x in official),
                commonAtomCount=len(repeated),
                changed=result["nearby"]["text"] != result["structure"]["text"],
                preparationSeconds=round(time.perf_counter() - started, 4),
            )
        finally:
            e.close()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "full-rag", "queries", "fixture", "output", "stats", "cache"):
        c.add_argument("--" + name, type=Path, required=True)
    a = c.parse_args()
    published = upstream(a.full_rag)
    queryrows = json.loads(a.queries.read_bytes())
    corpus = a.fixture / "corpus"
    corpus.mkdir(exist_ok=True, parents=True)
    manifest, rows, stats = {}, [], []
    db = sqlite3.connect(f"file:{a.database}?mode=ro", uri=True)
    with DenseEncoder(a.cache) as enc:
        for q in queryrows:
            assert set(q) == {"id", "domain", "question", "history"}
            pk = key(q["domain"], [*q["history"], {"speaker": "user", "text": q["question"]}])
            arms, info = views(q, published[pk], Collection(db, q["domain"]), enc, corpus, manifest)
            rows.append(dict(id=q["id"], question=ask(q), arms=arms))
            stats.append(dict(id=q["id"], **info))
            print(q["id"], info, flush=True)
    db.close()
    save(a.output, rows)
    save(a.stats, stats)
    save(a.fixture / "source-map.json", manifest)


if __name__ == "__main__":
    main()
