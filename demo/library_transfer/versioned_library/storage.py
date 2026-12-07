"""Count exactly reusable original text across revisions and unchanged libraries without model inference."""

import hashlib
import struct
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load

from . import prepare

COORD = struct.Struct("<III")


def stable_blocks(text):
    # Choose independently reproducible boundaries at source line ends. Force a split on long unbroken text.
    # A stable ending aligns neighboring versions again after an insertion or removal.
    begin = pos = 0
    for line in text.splitlines(keepends=True):
        pos += len(line)
        while pos - begin > 2700:
            end = begin + 2400
            space = text.rfind(" ", begin + 1800, end)
            if space >= 0:
                end = space + 1
            yield begin, end
            begin = end
        if pos - begin < 850:
            continue
        value = int.from_bytes(hashlib.blake2s(line.strip().encode(), digest_size=2).digest(), "little")
        if (line.strip() and value % 5 == 0) or pos - begin >= 2150:
            yield begin, pos
            begin = pos
    if begin < len(text):
        yield begin, len(text)


def blocks_stat(texts, grouped, ranges, partition):
    passages = Counter()
    previous = defaultdict(set)
    byte_lengths = {}
    n = reused_previous = total_bytes = 0
    digest = hashlib.sha256()
    lengths = []
    for i, slices in enumerate(ranges):
        seen = set()
        for a, b in slices:
            body = texts[i][a:b].encode()
            h = hashlib.sha256(body).digest()
            key = (grouped[i] if partition else None, h)
            n += 1
            lengths.append(b - a)
            total_bytes += len(body)
            passages[key] += 1
            byte_lengths[key] = len(body)
            reused_previous += h in previous[grouped[i]]
            seen.add(h)
            digest.update(COORD.pack(i, a, b))
            digest.update(h)
        previous[grouped[i]].update(seen)
    lengths.sort()
    distinct = len(passages)
    # Paired dense vectors use identical body strings as inputs. Metadata and posting lists remain on the host.
    return dict(
        occurrences=n,
        unique=distinct,
        originalPassageBytes=total_bytes,
        uniquePassageBytes=sum(byte_lengths.values()),
        sourceAddressesBytes=n * COORD.size,
        sharedDenseBytesAt384Float32=1536 * distinct,
        independentDenseBytesAt384Float32=1536 * n,
        one32BitPostingPerOccurrenceBytes=4 * n,
        vectorReusePercent=100 * (1 - distinct / n),
        copiedFromAnotherFileOfSameSeries=reused_previous,
        medianChars=lengths[len(lengths) // 2],
        addressesAndPayloadsDigest=digest.hexdigest(),
    )


def run():
    groups = {}
    observations = {}
    for domain in prepare.REVISIONS:
        root = prepare.OUT / domain
        docs = study.read(root / "documents.json")
        text = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
        series = [(d["kind"], d["category"], d["series"]) for d in docs]
        by_doc = defaultdict(list)
        for i, a, b in load(root / "coordinates.json.gz")["spans"]:
            by_doc[i].append((a, b))
        groups[domain] = (text, series, [by_doc[i] for i in range(len(docs))])
        groups[domain + " snapshots"] = (
            [v for i, v in enumerate(text) if docs[i]["kind"] != "changelog"],
            [v for i, v in enumerate(series) if docs[i]["kind"] != "changelog"],
            [by_doc[i] for i in range(len(docs)) if docs[i]["kind"] != "changelog"],
        )
    for name, folder in (
        ("ordinary prose", study.RECORDS / "paragraph-transfer/corpus"),
        ("independent agreements", study.RECORDS / "numbered-prose-transfer/corpus"),
    ):
        files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
        groups[name] = ([p.read_text() for p in files], [(p.name,) for p in files], None)
    for name, (texts, series, fixed) in groups.items():
        start = perf_counter()
        block = [list(stable_blocks(t)) for t in texts]
        for t, coords in zip(texts, block, strict=True):
            assert "".join(t[a:b] for a, b in coords) == t
        cases = {"sourceAligned": block}
        if fixed is not None:
            cases["ordinary500"] = fixed
        counts = {
            tag: {
                kind: blocks_stat(texts, series, ranges, partition)
                for kind, partition in (("library", False), ("series", True))
            }
            for tag, ranges in cases.items()
        }
        observations[name] = dict(
            files=len(texts),
            distinctSeries=len(set(series)),
            sourceBytes=sum(len(t.encode()) for t in texts),
            methods=counts,
        )
        print(
            name,
            len(texts),
            round(perf_counter() - start, 1),
            {k: round(v["library"]["vectorReusePercent"], 2) for k, v in counts.items()},
            flush=True,
        )
    study.write_once(
        prepare.OUT / "exact-content-reuse.json",
        dict(
            sources=observations,
            representation=study.filehash(Path(__file__)),
            limitation="Cardinalities for exact body-only embeddings. Titles and versions remain separately searchable "
            "and each occurrence retains a source address. Changing chunk boundaries can change ranking; no answer or "
            "Cosmos performance improvement follows from unique payload counts. The whole source is reconstructible "
            "from the source-aligned no-overlap blocks. Ordinary 500-token windows have a 50-token overlap.",
        ),
    )


if __name__ == "__main__":
    run()
