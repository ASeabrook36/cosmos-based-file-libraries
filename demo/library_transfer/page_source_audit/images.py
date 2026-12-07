"""Fetch exact pinned DocVQA image bytes by verified question ID and source row."""

import argparse
from io import BytesIO, RawIOBase
from pathlib import Path

import pyarrow.parquet as parquet
import requests
from PIL import Image

from demo.library_transfer.page_source_audit.audit import BASE, OUT, read, save, sha

DATASET = "pixparse/docvqa-single-page-questions"
REV = "13619c00b32b50729b6e50b4bb0aa4b355698f3f"
PREFIX = f"https://huggingface.co/datasets/{DATASET}/resolve/{REV}/"
LOCAL = Path("/private/tmp/library-public-bench/docvqa")


class Remote(RawIOBase):
    def __init__(self, path, size):
        self.path, self.size, self.position = path, size, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        if whence == 0:
            self.position = offset
        elif whence == 1:
            self.position += offset
        else:
            self.position = self.size + offset
        return self.position

    def read(self, length=-1):
        start = self.position
        if length < 0:
            length = self.size - start
        length = min(length, self.size - start)
        if length <= 0:
            return b""
        r = requests.get(
            PREFIX + self.path + f"?auditRange={start}-{length}",
            headers={"Range": f"bytes={start}-{start + length - 1}"},
            timeout=100,
        )
        r.raise_for_status()
        assert r.status_code == 206 and len(r.content) == length
        self.position += length
        return r.content


def populate_cache(cache, missing, selected):
    endpoint = f"https://huggingface.co/api/datasets/{DATASET}/tree/{REV}/data"
    response = requests.get(endpoint, timeout=30)
    response.raise_for_status()
    shards = sorted((z for z in response.json() if "validation" in z["path"]), key=lambda z: z["path"])
    assert len(shards) == 4
    for index, shard in enumerate(shards):
        targets = [selected[q]["row"] for q in missing if selected[q]["shard"] == index]
        if not targets:
            continue
        handle = Remote(shard["path"], shard["size"])
        archive = parquet.ParquetFile(handle)
        start = 0
        for group_no in range(archive.num_row_groups):
            end = start + archive.metadata.row_group(group_no).num_rows
            if any(start <= row < end for row in targets):
                group = archive.read_row_group(group_no, columns=["question_id", "other_metadata", "image"])
                for qid, q in selected.items():
                    if q["shard"] != index or not start <= q["row"] < end:
                        continue
                    item = group.slice(q["row"] - start, 1).to_pylist()[0]
                    assert item["question_id"] == q["question_id"] and item["other_metadata"] == q["other_metadata"]
                    original = item["image"]["bytes"]
                    (cache / (qid + ".png")).write_bytes(original)
                    save(
                        cache / (qid + ".json"),
                        dict(sha256=sha(original), id=qid, row=q["row"], shard=shard["path"], revision=REV),
                    )
            start = end


def fetch(extra):
    chosen = read(OUT / "visual-selection.json")["pages"]
    ids = {row["id"] for group in chosen.values() for row in group} | set(extra)
    rows = read(LOCAL / "selection.json")
    assert rows["revision"] == REV
    selected = {f"V{q['question_id']}": q for q in rows["selected"]}
    assert ids <= selected.keys()
    cache = LOCAL / ("pinned-image-cache-" + REV)
    cache.mkdir(exist_ok=True)
    destination = OUT / "images"
    destination.mkdir(parents=True, exist_ok=True)
    pending = []
    for qid in ids:
        receipt = destination / (qid + ".json")
        image_path = destination / (qid + ".png")
        if receipt.exists() and image_path.exists():
            assert sha(image_path.read_bytes()) == read(receipt)["sha256"] and read(receipt)["revision"] == REV
        else:
            pending.append(qid)
    missing = [q for q in pending if not (cache / (q + ".json")).is_file()]
    if missing:
        populate_cache(cache, missing, selected)
    for panel in ["A", "B"]:
        root = BASE / panel
        scope = read(root / "scope.json")
        geo = read(root / "geometry.json")
        for qid in sorted(set(pending) & scope.keys()):
            q = selected[qid]
            g = geo[scope[qid]]
            cached = read(cache / (qid + ".json"))
            buf = (cache / (qid + ".png")).read_bytes()
            assert (cached["id"], cached["row"], cached["sha256"], cached["revision"]) == (qid, q["row"], sha(buf), REV)
            im = Image.open(BytesIO(buf))
            im.verify()
            assert Image.open(BytesIO(buf)).size == (g["width"], g["height"])
            (destination / (qid + ".png")).write_bytes(buf)
            save(
                destination / (qid + ".json"),
                dict(
                    id=qid,
                    panel=panel,
                    document=scope[qid],
                    width=g["width"],
                    height=g["height"],
                    originalImage=q["other_metadata"]["image"],
                    originalRecord=q["question_id"],
                    revision=REV,
                    shard=cached["shard"],
                    row=q["row"],
                    source="pinned validation parquet image",
                    sha256=sha(buf),
                    format=im.format,
                ),
            )
            print(qid, len(buf), im.format, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extra", nargs="*", default=[])
    fetch(p.parse_args().extra)
