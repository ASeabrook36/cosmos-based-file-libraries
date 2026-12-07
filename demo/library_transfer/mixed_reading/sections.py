"""Adapt source-native section boundaries to character positions in the immutable retrieved document."""

import bisect
import hashlib
import json
import random
import re
import tarfile

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import prepare
from demo.library_transfer.linked_tables.reader import Span
from demo.library_transfer.reader.engine import HEADING


def markdown(text):
    pos = 0
    starts = []
    for s in text.splitlines(keepends=True):
        if HEADING.match(s):
            starts.append(pos)
        pos += len(s)
    return starts


def paper(record):
    parts = []
    starts = []
    length = 0

    def add(s, heading=False):
        nonlocal length
        if parts:
            length += 2
        if heading and s.strip():
            starts.append(length)
        parts.append(s)
        length += len(s)

    add(record["title"])
    add("Abstract", True)
    add(record["abstract"])
    for section in record["full_text"]:
        add(section["section_name"] or "", True)
        for p in section["paragraphs"]:
            add(p)
    # Captions stored outside the publisher's section hierarchy have an explicit end boundary.
    end = length
    for f in record["figures_and_tables"]:
        if f["caption"]:
            add(f["caption"])
    return "\n\n".join(parts), starts, end


def government(record):
    text = record["doc_text"]
    starts = set()
    for x in record["spans"].values():
        if not re.fullmatch(r"h[1-6]", x["tag"]):
            continue
        a, b = x["start_sp"], x["end_sp"]
        literal = x["text_sp"]
        assert text[a:b] == literal
        if literal.strip():
            starts.add(a + len(literal) - len(literal.lstrip()))
    return text, sorted(starts), len(text)


def original_sections(base, lib):
    pub = study.read(base / "provenance.json")
    with tarfile.open(prepare.DATA / "qasper.tgz") as tar:
        papers = json.load(tar.extractfile("qasper-train-v0.3.json"))
    files = study.read(prepare.DATA / "d2-doc.json")["doc_data"]
    govt = {k: v for ds in files.values() for k, v in ds.items()}
    result = {}
    for row in pub:
        name = row["document"]
        if name not in lib.sources:
            continue
        s = lib.sources[name].text
        key = row["upstream"]
        if key in papers:
            projected, starts, end = paper(papers[key])
            assert projected == s
        elif key in govt:
            projected, starts, end = government(govt[key])
            assert projected == s
        else:
            starts, end = markdown(s), len(s)
        if starts:
            result[name] = [
                Span(name, a, b) for a, b in zip(starts, [*starts[1:], end], strict=True) if a < b and s[a:b].strip()
            ]
    return result


def displaced(doc, spans, text):
    # Keep the same covered extent and the same original word lengths in another deterministic order.
    words = [m.start() for m in re.compile(r"\S+").finditer(text, spans[0].start, spans[-1].end)]
    lengths = [bisect.bisect_left(words, s.end) - bisect.bisect_left(words, s.start) for s in spans]
    random.Random(int(hashlib.sha256(doc.encode()).hexdigest()[:16], 16)).shuffle(lengths)
    offsets = [spans[0].start]
    n = 0
    for k in lengths[:-1]:
        n += k
        offsets.append(words[n])
    offsets.append(spans[-1].end)
    return [Span(doc, a, b) for a, b in zip(offsets, offsets[1:], strict=False) if a < b]
