"""Represent a page by a fixed small set of source-indexed visual vectors, without query or answer access."""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np

from . import weights

OUT = Path(__file__).resolve().parents[3] / "records" / "library-transfer-20261206" / "visual-library-search"
K = 32


def normalize(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def representatives(x, count=K):
    if len(x) <= count:
        return np.arange(len(x), dtype=np.int32)
    current = int(np.argmax(x @ normalize(x.mean(axis=0))))
    selected = []
    similarity = np.full(len(x), -np.inf, dtype=np.float32)
    for _ in range(count):
        selected.append(current)
        similarity = np.maximum(similarity, x @ x[current])
        current = int(np.argmin(similarity))
        if similarity[current] >= 1 - 1e-6:
            break
    centers = x[selected]
    for _ in range(4):
        group = np.argmax(x @ centers.T, axis=1)
        centers = np.stack(
            [normalize(x[group == j].mean(axis=0)) if np.any(group == j) else v for j, v in enumerate(centers)]
        )
    group = np.argmax(x @ centers.T, axis=1)
    ids = []
    for j, v in enumerate(centers):
        members = np.flatnonzero(group == j)
        if len(members):
            ids.append(members[int(np.argmax(x[members] @ v))])
    return np.asarray(ids, dtype=np.int32)


def contiguous(x, count=K):
    ids = []
    for block in np.array_split(np.arange(len(x)), min(count, len(x))):
        ids.append(block[int(np.argmax(x[block] @ normalize(x[block].mean(axis=0))))])
    return np.asarray(ids, dtype=np.int32)


def quantize(x):
    scales = (np.max(np.abs(x), axis=1) / 127).astype(np.float16)
    codes = np.rint(x / np.maximum(scales.astype(np.float32)[:, None], 1e-8)).clip(-127, 127).astype(np.int8)
    return codes, scales


def decode(codes, scales):
    return codes.astype(np.float32) * scales.astype(np.float32)[:, None]


def build(collection):
    from demo.library_transfer.eval import study

    base = OUT / collection
    root = weights.ROOT / "compact"
    root.mkdir(exist_ok=True)
    src = Path(__file__)
    cfg = dict(
        method=study.filehash(src),
        protocol=study.filehash(src.with_name("compression.md")),
        k=K,
        fullSource=study.filehash(base / "encoding-complete.json"),
    )
    study.write_once(base / "compact-lock.json", cfg)
    rows = []
    for r in study.read(base / "pages.json"):
        key = "p-" + r["id"]
        original = weights.ROOT / "embeddings" / (key + ".npy")
        code = root / (key + ".npz")
        assert study.filehash(original) == study.read(base / "encoding" / (key + ".json"))["embedding"]
        x = np.load(original, allow_pickle=False).astype(np.float32)
        start = perf_counter()
        picked = representatives(x)
        ct = perf_counter() - start
        ord_ids = contiguous(x)
        full, scales = quantize(x)
        assert len(x) < 65536 and len(np.unique(picked)) == len(picked)
        values = dict(
            full=full,
            scales=scales,
            compact=full[picked],
            compactScales=scales[picked],
            compactOffsets=picked.astype(np.uint16),
            ordered=full[ord_ids],
            orderedScales=scales[ord_ids],
            orderedOffsets=ord_ids.astype(np.uint16),
        )
        if code.exists():
            with np.load(code, allow_pickle=False) as old:
                assert all(np.array_equal(old[k], v) for k, v in values.items())
        else:
            temp = code.with_suffix(".pending")
            with temp.open("wb") as f:
                np.savez(f, **values)
            temp.replace(code)
        rows.append(
            dict(
                id=r["id"],
                sha256=study.filehash(code),
                seconds=ct,
                compactBytes=sum(values[k].nbytes for k in ("compact", "compactScales", "compactOffsets")),
                orderedBytes=sum(values[k].nbytes for k in ("ordered", "orderedScales", "orderedOffsets")),
                fullInt8Bytes=full.nbytes + scales.nbytes,
                fullHalfBytes=x.size * 2,
            )
        )
    dst = base / "compact.json"
    if not dst.exists():
        study.qc.save(dst, rows)
    else:
        assert [r["sha256"] for r in rows] == [r["sha256"] for r in study.read(dst)]
    print(collection, len(rows), sum(r["compactBytes"] for r in rows), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("collection", choices=("pdf", "scan"))
    build(p.parse_args().collection)
