"""Bind explicitly named outlets and publication dates to independent evidence requests."""

import argparse
import calendar
import itertools
import json
import re
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid, terms


def normalize(s):
    return " ".join(re.findall(r"[^\W_]+", s.casefold()))


MONTH = {n.casefold(): i for i in range(1, 13) for n in (calendar.month_name[i], calendar.month_abbr[i])}
DATE = re.compile(
    r"\b(" + "|".join(sorted(MONTH, key=len, reverse=True)) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d{2})\b",
    re.I,
)
PUBLISHED = re.compile(
    r"(?:published|reported|article|report|story|coverage|post|piece|issue|edition)[^.,;!?]{0,36}?\b(?:on|dated|from|of)?\s*$",
    re.I,
)
BOUNDARY = re.compile(r"[,;?]|\s+(?:and|while|whereas|before|after|compared (?:with|to)|versus|as well as)\s+", re.I)


class Fields:
    def __init__(self, meta):
        self.meta = meta
        owners = defaultdict(set)
        for row in meta.values():
            src = normalize(row["source"] or "")
            for alias in (src, src.removeprefix("the ")):
                if len(alias) > 2:
                    owners[alias].add(src)
        self.aliases = {a: next(iter(values)) for a, values in owners.items() if len(values) == 1}
        self.matcher = re.compile(
            r"(?<!\w)(?:"
            + "|".join(
                r"[^\w]+".join(re.escape(w) for w in a.split()) for a in sorted(self.aliases, key=len, reverse=True)
            )
            + r")(?!\w)",
            re.I,
        )
        self.sources = {f: normalize(v["source"] or "") for f, v in meta.items()}
        self.dates = {f: v["published_at"][:10] for f, v in meta.items()}

    def slots(self, question):
        matches = list(self.matcher.finditer(question))
        if not matches:
            return []
        bounds = [0]
        for left, right in zip(matches, matches[1:], strict=False):
            joins = list(BOUNDARY.finditer(question, left.end(), right.start()))
            word = [
                m for m in joins if m[0].strip().lower() in {"and", "while", "whereas", "before", "after", "versus"}
            ]
            cut = (word[-1] if word else joins[-1]).end() if joins else right.start()
            bounds.append(cut)
        bounds.append(len(question))
        slots = []
        for i, m in enumerate(matches):
            src = self.aliases[normalize(m[0])]
            part = question[bounds[i] : bounds[i + 1]].strip(" .,;")
            dates = []
            for d in DATE.finditer(part):
                try:
                    value = date(int(d[3]), MONTH[d[1].lower()], int(d[2])).isoformat()
                except ValueError:
                    continue
                if PUBLISHED.search(part[max(0, d.start() - 60) : d.start()]):
                    dates.append(value)
            possible = {f for f, s in self.sources.items() if s == src}
            candidates = {f for f in possible if self.dates[f] in dates} if dates else set()
            slots.append((part, candidates or possible, src, sorted(dates)))
        return slots


def rrf(scores):
    out = np.empty(len(scores))
    out[np.argsort(-scores, kind="stable")] = 1 / (12 + np.arange(len(scores)))
    return out


class NewsReader:
    def __init__(self, engine, meta):
        self.e = engine
        self.fields = Fields(meta)
        self.headers = {doc: [k for k in engine.by_doc[doc] if engine.atoms[k].line <= 2] for doc in engine.docs}
        text = []
        for u in engine.flat:
            m = meta[u.doc]
            d = date.fromisoformat(m["published_at"][:10])
            text.append(
                "\n".join(
                    [
                        m["title"],
                        m["source"] or "",
                        m["author"] or "",
                        d.isoformat(),
                        f"{calendar.month_name[d.month]} {d.day}, {d.year}",
                        u.text,
                    ]
                )
            )
        self.index = Hybrid(text, engine.encoder)

    def groups(self, ranked, kind, query):
        e = self.e
        query_words = set(terms(query))
        groups = []
        for idx in ranked:
            u = e.flat[idx]
            keys = list(u.keys)
            if kind == "near":
                ids = e.by_doc[u.doc]
                keys = list(range(max(ids[0], keys[0] - 2), min(ids[-1], keys[-1] + 2) + 1))
            elif kind == "compact":
                body = [k for k in keys if e.atoms[k].line > 2] or keys

                def priority(k):
                    ws = set(terms(e.atoms[k].text))
                    return len(ws & query_words) / max(1, len(ws)) ** 0.5

                selected = sorted(body, key=priority, reverse=True)[:2]
                keys = sorted(selected)
            groups.append(self.headers[u.doc])
            groups.append(keys)
        return groups

    def packet(self, q):
        e = self.e
        t = time.perf_counter()
        slots = self.fields.slots(q)
        queries = list(dict.fromkeys([q, *[s[0] for s in slots]]))
        vectors = e.encoder.encode(queries, cache=False)
        raw = {s: rrf(self.index.scores(s, v)) for s, v in zip(queries, vectors, strict=True)}
        ordinary = np.argsort(-raw[q], kind="stable")
        rankings = {}
        for name, restrict in (("split", False), ("fielded", True)):
            choices = []
            for part, docs, _, _ in slots:
                rank = np.argsort(-(0.65 * raw[part] + 0.35 * raw[q]), kind="stable")
                choices.append([i for i in rank if not restrict or e.flat[i].doc in docs])
            # Cover each explicitly requested source once before adding a second passage from any slot.
            first = [i for wave in itertools.zip_longest(*(v[:5] for v in choices)) for i in wave if i is not None]
            rankings[name] = list(dict.fromkeys([*first, *ordinary]))
        prepared = time.perf_counter()
        out = {}
        for arm, rank, shape in (
            ("flat", ordinary, "flat"),
            ("nearby", ordinary, "near"),
            ("split", rankings["split"], "flat"),
            ("fielded", rankings["fielded"], "flat"),
            ("fieldNearby", rankings["fielded"], "near"),
            ("fieldCompact", rankings["fielded"], "compact"),
        ):
            start = time.perf_counter()
            packet = e._pack(self.groups(rank[:100], shape, q), 900)
            out[arm] = {**packet, "renderMs": 1000 * (time.perf_counter() - start)}
        return out, dict(
            slots=[dict(source=src, dates=dates, eligibleDocuments=len(docs)) for _, docs, src, dates in slots],
            jointRankingMs=1000 * (prepared - t),
        )

    def close(self):
        self.index.db.close()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "queries", "cache", "out", "stats"):
        c.add_argument("--" + n, type=Path, required=True)
    a = c.parse_args()
    with DenseEncoder(a.cache) as encoder:
        e = Engine(a.fixture / "corpus", encoder)
        meta = json.loads((a.fixture / "provenance.json").read_bytes())["files"]
        index = NewsReader(e, meta)
        try:
            views = []
            stats = []
            for q in json.loads(a.queries.read_bytes()):
                assert set(q) == {"id", "question"}
                arms, row = index.packet(q["question"])
                views.append({**q, "arms": arms})
                stats.append({"id": q["id"], **row})
            a.out.write_text(json.dumps(views, indent=2) + "\n")
            a.stats.write_text(json.dumps(stats, indent=2) + "\n")
        finally:
            index.close()
            e.close()


if __name__ == "__main__":
    main()
