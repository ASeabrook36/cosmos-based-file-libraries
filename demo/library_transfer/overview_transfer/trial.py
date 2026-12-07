"""Replay one frozen representative-topic reader on unrelated long-document overview tasks."""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.meeting import reader
from demo.library_transfer.reader import DenseEncoder

SOURCES = {
    "gov": ("overview-gov.parquet", "4e21184e01ae8017e2c036e180fe5e541fef60a0", "report", "report"),
    "bills": ("overview-bills.parquet", "3d8510441c06a3d9dfb32eb0d7f80151730bcc4f", "text", "bill"),
    "screen": ("overview-screen.zip", "927b875150ac8f02262ddd3b078d33a9debc935b", "input", "episode"),
}
ORDER = ("lead", "ends", "even")
SENTENCES = re.compile(r"\n+|(?<=[.!?])\s+(?=[A-Z“\"])")
WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def samples(path, family):
    def items():
        if family == "screen":
            with zipfile.ZipFile(path) as archive, archive.open("summ_screen_fd/validation.jsonl") as data:
                for line in data:
                    item = json.loads(line)
                    yield item["input"], item["output"]
        else:
            for batch in pq.ParquetFile(path).iter_batches(batch_size=32, columns=[SOURCES[family][2], "summary"]):
                for row in batch.to_pylist():
                    yield row[SOURCES[family][2]], row["summary"]

    seen = set()
    best = []
    for body, ref in items():
        if len(body.split()) < 1200:
            continue
        sha = digest(body)
        if sha in seen:
            continue
        seen.add(sha)
        key = digest("overview-transfer-20261206 " + sha)
        if len(best) < 24 or key < best[-1][0]:
            best = sorted([*best, (key, sha, body, ref)])[:24]
    assert len(best) == 24 and all(r[-1] for r in best)
    return len(seen), best


def boundaries(body):
    spans = []
    pos = 0
    for m in SENTENCES.finditer(body):
        if body[pos : m.start()].strip():
            spans.append((pos, m.start()))
        pos = m.end()
    if body[pos:].strip():
        spans.append((pos, len(body)))
    return spans


class Overview(reader.Transcript):
    def priorities(self, q, vec, scores, arm):
        groups = self.groups[110]
        ids = list(range(len(groups)))
        if arm == "lead":
            order = ids
        elif arm == "ends":
            order = sorted(ids, key=lambda i: (min(i, len(ids) - 1 - i), i))
        elif arm == "even":
            centers = np.linspace(0, len(ids) - 1, min(8, len(ids))).round().astype(int)
            order = sorted(ids, key=lambda i: (min(abs(centers - i)), i))
        else:
            # This argument switches the fixed selector into its whole-document branch.
            # The lexical scores and embedding retain the actual user question.
            yield from super().priorities("Summarize the whole meeting.", vec, scores, arm)
            return
        for i in order:
            yield groups[i]


def prepare(data, out, cache, family):
    filename, rev, _, label = SOURCES[family]
    path = data / filename
    target = out / family
    target.mkdir(parents=True, exist_ok=True)
    n, chosen = samples(path, family)
    q = f"Summarize the whole {label}."
    study.write_once(
        target / "design.json",
        dict(
            revision=rev,
            archiveSHA256=study.filehash(path),
            eligible=n,
            sourceSHA256=[s[1] for s in chosen],
            question=q,
            allowedTokens=900,
            method=study.filehash(Path(__file__)),
            parent=study.filehash(Path(reader.__file__)),
            protocol=study.filehash(Path(__file__).with_name("protocol.md")),
        ),
    )
    with DenseEncoder(cache) as encoder:
        for number, (_, sha, body, _) in enumerate(chosen):
            dest = target / (sha + ".json")
            if dest.is_file():
                continue
            spans = boundaries(body)
            turns = [dict(speaker="", content=body[a:b]) for a, b in spans]
            start = perf_counter()
            doc = Overview(turns, encoder)
            cost = perf_counter() - start
            try:
                vector = encoder.encode([q], cache=False)[0]
                scores = {s: ix.scores(q, vector) for s, ix in doc.indices.items()}
                packets = {}
                for arm in (*reader.ARMS, *ORDER):
                    result = doc.packet(q, vector, scores, arm)
                    coords = [[spans[i][0] + a, spans[i][0] + b] for i, a, b in result["source"]]
                    assert all(
                        body[lo:hi] == turns[i]["content"][a:b]
                        for (lo, hi), (i, a, b) in zip(coords, result["source"], strict=True)
                    )
                    packets[arm] = dict(tokens=result["tokens"], ranges=coords, assemblyMs=result["assemblyMs"])
                study.write_once(
                    dest,
                    dict(
                        sourceSHA256=sha,
                        words=len(body.split()),
                        indexSeconds=cost,
                        vectors={k: len(v.vectors) for k, v in doc.indices.items()},
                        arms=packets,
                    ),
                )
            finally:
                doc.close()
            print(family, number + 1, flush=True)


def grams(text, n):
    words = WORDS.findall(text.casefold())
    return set(zip(*(words[i:] for i in range(n)), strict=False))


def score(data, out, family):
    folder = out / family
    design = study.read(folder / "design.json")
    assert design["method"] == study.filehash(Path(__file__))
    path = data / SOURCES[family][0]
    assert design["archiveSHA256"] == study.filehash(path)
    _, chosen = samples(path, family)
    rows = []
    for i, (_, sha, body, ref) in enumerate(chosen):
        assert design["sourceSHA256"][i] == sha
        result = study.read(folder / (sha + ".json"))
        ref2, source12 = grams(ref, 2), grams(body, 12)
        sentences = [ref[a:b] for a, b in boundaries(ref)]
        anchored = [g for sent in sentences if (g := grams(sent, 12) & source12)]
        arms = {}
        for arm, packet in result["arms"].items():
            ranges = sorted(packet["ranges"])
            joined = []
            for a, b in ranges:
                if joined and not body[joined[-1][1] : a].strip():
                    joined[-1][1] = max(b, joined[-1][1])
                else:
                    joined.append([a, b])
            excerpts = [body[a:b] for a, b in joined]
            visible2 = set.union(set(), *(grams(t, 2) for t in excerpts))
            visible12 = set.union(set(), *(grams(t, 12) for t in excerpts))
            arms[arm] = dict(
                bigram=len(ref2 & visible2) / max(1, len(ref2)),
                anchor=mean(bool(g & visible12) for g in anchored) if anchored else None,
                tokens=packet["tokens"],
            )
        rows.append(
            dict(
                sourceSHA256=sha, half=i // 12 + 1, referenceSentences=len(sentences), anchored=len(anchored), arms=arms
            )
        )
    summary = {}
    for half, group in ((0, rows), (1, rows[:12]), (2, rows[12:])):
        summary[half] = {}
        for arm in (*reader.ARMS, *ORDER):
            stats = {}
            for key in ("bigram", "anchor", "tokens"):
                values = [r["arms"][arm][key] for r in group if r["arms"][arm][key] is not None]
                stats[key] = mean(values) if values else None
            summary[half][arm] = stats
    paired = {}
    for arm in (*reader.ARMS, *ORDER):
        for name in ("bigram", "anchor"):
            delta = np.array(
                [
                    r["arms"]["topicParents"][name] - r["arms"][arm][name]
                    for r in rows
                    if r["arms"][arm][name] is not None
                ]
            )
            if len(delta):
                rng = np.random.default_rng(5698)
                paired[arm + " " + name] = list(
                    100 * np.quantile(rng.choice(delta, (5000, len(delta))).mean(axis=1), [0.025, 0.975])
                )
    study.write_once(
        folder / "outcomes.json", dict(dom=family, files=len(rows), summary=summary, paired95PP=paired, rows=rows)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--family", choices=SOURCES, required=True)
    for name in ("data", "out", "cache"):
        cli.add_argument("--" + name, type=Path, required=True)
    a = cli.parse_args()
    prepare(a.data, a.out, a.cache, a.family)
    score(a.data, a.out, a.family)
