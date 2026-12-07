"""Recover whole original Wikipedia revisions without placing the full release in the repository."""

import argparse
import gzip
import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication.selection import UNSUITABLE

from . import select

ARCHIVE = select.DATA / "feverous-wiki-pages.zip"
SIZE = 9906569155
CACHE = select.DATA / "feverous-shards"
TITLE = re.compile(rb'"title"\s*:\s*("(?:[^"\\]|\\.)*")')
LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


def cache_raw(data):
    sha = select.digest(data)
    file = CACHE / "blobs" / (sha + ".gz")
    if not file.exists():
        file.write_bytes(gzip.compress(data, compresslevel=2, mtime=0))
    return sha


def scan(member, needed, index):
    nonce = select.digest("\n".join(sorted(needed)))
    receipt = CACHE / (("index-" if index else "selected-") + Path(member).stem + "-" + nonce[:12] + ".json")
    if receipt.exists():
        return study.read(receipt)
    found, random_docs = {}, {}
    names = io.BytesIO()
    count = 0
    with zipfile.ZipFile(ARCHIVE) as z, z.open(member) as stream, io.BufferedReader(stream, 2**20) as buf:
        for raw in buf:
            match = TITLE.search(raw)
            if not match:
                raise ValueError(f"Missing title field in {member} at page {count}")
            encoded = match[1]
            name = select.title(json.loads(encoded))
            count += 1
            if index:
                names.write(encoded + b"\n")
            take_random = index and len(raw) >= 1024 and len(raw) <= 1024 * 1024 and select.digest(encoded)[:3] <= "002"
            if name not in needed and not take_random:
                continue
            page = json.loads(raw)
            assert select.title(page["title"]) == name
            if name in needed or not UNSUITABLE.search(name):
                sha = cache_raw(raw)
                doc = dict(title=name, sha256=sha, member=member)
                if name in needed:
                    found[name] = doc
                if take_random:
                    random_docs[name] = doc
    if index:
        path = CACHE / (Path(member).stem + "-titles.jsonl.gz")
        path.write_bytes(gzip.compress(names.getvalue(), compresslevel=1, mtime=0))
    result = dict(member=member, count=count, found=found, candidates=random_docs)
    study.write_once(receipt, result)
    return result


def ordered_results(members, wanted, index):
    scans = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for i, result in enumerate(pool.map(scan, members, wanted, repeat(index)), 1):
            scans.append(result)
            if i % 50 == 0:
                print("Indexed" if index else "Recovered", i, "/", len(members), "shards", flush=True)
    return scans


def page_links(page):
    todo = [page]
    links = set()
    while todo:
        obj = todo.pop()
        if isinstance(obj, dict):
            todo.extend(obj.values())
        elif isinstance(obj, list):
            todo.extend(obj)
        elif isinstance(obj, str) and "[[" in obj:
            links.update(select.title(m[1]) for m in LINK.finditer(obj))
    return links


def read_blob(doc):
    raw = gzip.decompress((CACHE / "blobs" / (doc["sha256"] + ".gz")).read_bytes())
    assert select.digest(raw) == doc["sha256"]
    return raw


def run():
    assert ARCHIVE.stat().st_size == SIZE
    (CACHE / "blobs").mkdir(parents=True, exist_ok=True)
    seal = study.read(select.OUT / "selection-lock.json")
    targets = {p: set(study.read(select.OUT / p / "selection-titles.json")) for p in "AB"}
    assert not targets["A"] & targets["B"]
    needed = set.union(*targets.values())
    with zipfile.ZipFile(ARCHIVE) as z:
        members = sorted(
            f.filename for f in z.infolist() if re.fullmatch(r"FeverousWikiv1/wiki_\d+\.jsonl", f.filename)
        )
    scans = ordered_results(members, repeat(needed), True)
    originals = {name: d for s in scans for name, d in s["found"].items()}
    random_pool = {name: d for s in scans for name, d in s["candidates"].items() if name not in needed}
    excluded = set(needed)
    link_options, random_choices = {}, {}
    for panel in "AB":
        sampled = sorted(random_pool.keys() - excluded, key=lambda n, p=panel: select.rank("random/" + p, n))[:240]
        assert len(sampled) == 240
        random_choices[panel] = sampled
        excluded.update(sampled)
    for panel in "AB":
        links = set()
        for name in sorted(targets[panel] & originals.keys()):
            links.update(page_links(json.loads(read_blob(originals[name]))))
        available = [n for n in links - excluded if not UNSUITABLE.search(n)]
        link_options[panel] = sorted(available, key=lambda n, p=panel: select.rank("linked/" + p, n))[:240]
        excluded.update(link_options[panel])
    lookup = set.union(*(set(v) for v in link_options.values()))
    per_member = defaultdict(set)
    for member in members:
        index = CACHE / (Path(member).stem + "-titles.jsonl.gz")
        for line in gzip.decompress(index.read_bytes()).splitlines():
            title = select.title(json.loads(line))
            if title in lookup:
                per_member[member].add(title)
    more = ordered_results(list(per_member), per_member.values(), False)
    linked = {n: d for r in more for n, d in r["found"].items()}
    by_panel = {}
    for panel in "AB":
        fixed = sorted(targets[panel] & originals.keys())
        extra = [n for n in link_options[panel] if n in linked][:96]
        docs = (
            [originals[n] for n in fixed] + [random_pool[n] for n in random_choices[panel]] + [linked[n] for n in extra]
        )
        base = select.OUT / panel
        (base / "sources").mkdir(exist_ok=True)
        for doc in docs:
            raw = read_blob(doc)
            file = base / "sources" / (doc["sha256"] + ".json.gz")
            if not file.exists():
                file.write_bytes(gzip.compress(raw, compresslevel=5, mtime=0))
            assert select.digest(gzip.decompress(file.read_bytes())) == doc["sha256"]
        neutral = sorted(docs, key=lambda d: select.rank("index", d["sha256"]))
        study.write_once(base / "library.json", neutral)
        by_panel[panel] = dict(
            verifiedEvidenceSources=len(fixed),
            randomSources=len(random_choices[panel]),
            linkedSources=len(extra),
            missingTargets=sorted(targets[panel] - originals.keys()),
            library=study.filehash(base / "library.json"),
            selection=seal["panels"][panel]["release"],
        )
    with ARCHIVE.open("rb") as raw:
        digest = hashlib.file_digest(raw, "sha256").hexdigest()
    study.write_once(
        select.OUT / "libraries-lock.json",
        dict(
            archiveSHA256=digest,
            archiveBytes=SIZE,
            members=len(members),
            scannedPages=sum(r["count"] for r in scans),
            panels=by_panel,
            source="https://fever.ai/download/feverous/feverous-wiki-pages.zip",
            code=study.filehash(Path(__file__)),
        ),
    )
    print("Original libraries sealed", by_panel, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    run()
