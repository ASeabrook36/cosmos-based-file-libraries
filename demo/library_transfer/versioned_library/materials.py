"""Build source windows, version inventories, and auditable before-and-after locations."""

import argparse
import difflib
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from time import perf_counter

from packaging.version import InvalidVersion, Version

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader import DenseEncoder

from . import prepare


def ordinal(version):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", version):
        return ("date", version)
    try:
        return ("number", Version(re.sub(r"^(?:go|v)(?=\d)", "", version, flags=re.I)))
    except InvalidVersion:
        return None


def header_span(text):
    end = re.search(r"\n\s*\n", text)
    version = re.search(r"^(?:Version|Source):[^\n]+", text[:800], re.M)
    if version:
        ends = [m.end() for m in re.finditer(r"^(?:Version|Source):[^\n]+", text[:800], re.M)]
        return [0, max(ends)]
    return [0, end.start() if end else min(len(text), 200)]


def header(doc):
    return " / ".join([doc["category"].replace("_", " "), doc["title"], doc["version"]])


def spans_for(lines, starts, lo, hi):
    if not lines:
        return []
    # A neighboring unchanged line on an empty side allows the reader to see the original surrounding context.
    a, b = max(0, lo - 1), min(len(lines), hi + 1)
    if a == b:
        return []
    return [starts[a], starts[b]]


def edits(before, after):
    def lines(text):
        ls = text.splitlines(keepends=True)
        starts = [0]
        for line in ls:
            starts.append(starts[-1] + len(line))
        return ls, starts

    old, oa = lines(before)
    new, na = lines(after)
    # Skip the release wrapper when aligning snapshots. It always changes, even when the body is identical.
    a0, b0 = header_span(before)[1], header_span(after)[1]
    matcher = difflib.SequenceMatcher(None, old, new)
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag == "equal" or (oa[b] <= a0 + 2 and na[d] <= b0 + 2):
            continue
        if not ("".join(old[a:b]).strip() or "".join(new[c:d]).strip()):
            continue
        left, right = spans_for(old, oa, a, b), spans_for(new, na, c, d)
        if left and right:
            yield left, right


def pieces(src, lo, hi):
    segment = src[lo:hi]
    if len(segment) < 350:
        return [(lo, hi)]
    return [(lo + n.lo, lo + n.hi) for n in Source(segment).windows(170, 20)]


def build(domain):
    start = perf_counter()
    dest = prepare.OUT / domain
    lock = study.read(dest / "lock.json")
    assert lock["source"] == study.filehash(dest / "documents.json")
    docs = study.read(dest / "documents.json")
    originals = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
    spans, flat_text, links, changes, headers = [], [], [], [], []
    groups = defaultdict(list)
    for i, (d, txt) in enumerate(zip(docs, originals, strict=True)):
        src = Source(txt)
        hdr = header(d)
        units = src.windows(500, 50)
        for n in units:
            spans.append([i, n.lo, n.hi])
            flat_text.append(hdr + "\n" + txt[n.lo : n.hi])
        headers.append(header_span(txt))
        groups[d["kind"], d["category"], d["series"]].append(i)
    skipped = {}
    matched_pairs = 0
    for group, ix in groups.items():
        if group[0] == "changelog":
            continue
        keys = [ordinal(docs[i]["version"]) for i in ix]
        if any(k is None for k in keys) or len({k[0] for k in keys}) != 1 or len(set(keys)) != len(keys):
            skipped["/".join(group)] = [docs[i]["version"] for i in ix]
            continue
        ordered = [i for _, i in sorted(zip(keys, ix, strict=True))]
        for a, b in pairwise(ordered):
            matched_pairs += 1
            old, new = originals[a], originals[b]
            for ls, rs in edits(old, new):
                oldparts = pieces(old, *ls)
                newparts = pieces(new, *rs)
                length = max(len(oldparts), len(newparts))
                for j in range(length):
                    left = oldparts[j * len(oldparts) // length]
                    right = newparts[j * len(newparts) // length]
                    links.append([[a, *left], [b, *right]])
                    changes.append(
                        header(docs[a])
                        + " -> "
                        + header(docs[b])
                        + "\n"
                        + old[left[0] : left[1]]
                        + "\n"
                        + new[right[0] : right[1]]
                    )
    cache = prepare.DATA / domain / "vector-cache.sqlite"
    store(dest / "coordinates.json.gz", dict(spans=spans, changes=links, headers=headers))
    index_material = prepare.DATA / domain / "index-text.json.gz"
    store(index_material, dict(flat=flat_text, changes=changes))
    prepared = perf_counter()
    counts = {}
    with DenseEncoder(cache) as enc:
        for name, data in (("flat", flat_text), ("changes", changes)):
            t = perf_counter()
            inferred = enc.inferred
            for i in range(0, len(data), 128):
                enc.encode(data[i : i + 128])
                if i % 8192 == 0:
                    print(domain, name, i, "/", len(data), flush=True)
            counts[name] = dict(
                seconds=perf_counter() - t,
                embeddings=len(set(data)),
                newEncodes=enc.inferred - inferred,
                vectorBytes=len(set(data)) * 384 * 4,
            )
    costs = dest / "ingestion.json"
    if not costs.exists():
        study.qc.save(
            costs,
            dict(
                preparationSeconds=prepared - start,
                encoding=counts,
                sqliteBytes=cache.stat().st_size,
                coordinateTransferBytes=(dest / "coordinates.json.gz").stat().st_size,
            ),
        )
    study.write_once(
        dest / "index-lock.json",
        dict(
            code=study.filehash(Path(__file__)),
            source=study.filehash(dest / "lock.json"),
            coordinates=study.filehash(dest / "coordinates.json.gz"),
            texts=study.filehash(index_material),
            passages=len(spans),
            pairedEdits=len(links),
            comparedRevisionPairs=matched_pairs,
            unorderedSeries=skipped,
        ),
    )
    print(domain, len(spans), len(links), matched_pairs, "indexed", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("domain", choices=prepare.REVISIONS)
    build(cli.parse_args().domain)
