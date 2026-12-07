"""Rank production chunks exactly as emitted and attach original character coordinates."""

import asyncio
import bisect
import hashlib
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.reader.engine import HEADING, Hybrid, clean, tokens
from fli.chunking import Chunker, TiktokenTokenizer, split_sentences
from fli.extraction import _MD_HEADING, extract


@dataclass(frozen=True)
class Piece:
    start: int
    end: int
    line: int
    column: int


@dataclass
class NativeChunk:
    document: str
    index: int
    text: str
    heading: str | None
    revision: str
    pieces: list[Piece]


def locate_chunks(path, corpus):
    raw = path.read_bytes()
    source = raw.decode("utf-8")
    name = path.relative_to(corpus).as_posix()
    extracted = asyncio.run(extract(raw, filename=name, content_type="text/markdown", ocr=None))
    assert extracted.outcome == "ok" and not extracted.ocr_applied
    chunker = Chunker(TiktokenTokenizer())
    original = chunker.chunk(extracted.sections)
    lines = source.splitlines(keepends=True)
    offsets, offset = [], 0
    for ln in lines:
        offsets.append(offset)
        offset += len(ln)
    title = next((clean(m[2]) for ln in lines if (m := HEADING.match(ln)) and len(m[1]) == 1), path.stem)
    rev = hashlib.sha256(raw).hexdigest()
    output = []
    previous = 0
    for section in extracted.sections:
        body_at = source.index(section.text, previous)
        body_end = body_at + len(section.text)
        heading_at = None
        if section.heading:
            n = bisect.bisect_right(offsets, body_at) - 1
            for k in range(n - 1, -1, -1):
                m = _MD_HEADING.match(lines[k].rstrip("\r\n"))
                if m:
                    assert m[1].strip() == section.heading
                    heading_at = offsets[k] + lines[k].index(section.heading, m.start(1))
                    break
            assert heading_at is not None
        previous = body_end
        head, body = chunker._bounded(section)
        prefix = head + "\n" if head else ""
        budget = max(1, chunker.target - chunker.count(prefix))
        # The original parser may split or normalize boundaries. Only verbatim units receive receipts.
        long_head = bool(section.heading and body != section.text)
        if long_head:
            assert body == section.heading + "\n" + section.text
        units = []
        coords = []
        cursor = 0
        for sentence in split_sentences(body):
            start = body.index(sentence, cursor)
            cursor = start + len(sentence)
            chunks = [sentence]
            encoded = chunker.tokenizer.encode(sentence)
            if len(encoded) > budget:
                chunks = [
                    chunker.tokenizer.decode(encoded[i : i + budget]).strip() for i in range(0, len(encoded), budget)
                ]
            inner = 0
            for unit in chunks:
                if not unit:
                    continue
                local = sentence.index(unit, inner)
                inner = local + len(unit)
                at = start + local
                if long_head and at < len(section.heading):
                    absolute = heading_at + at
                else:
                    absolute = body_at + at - (len(section.heading) + 1 if long_head else 0)
                assert source[absolute : absolute + len(unit)] == unit
                units.append(unit)
                coords.append(absolute)
        stream = " ".join(units)
        starts = []
        pos = 0
        for unit in units:
            starts.append(pos)
            pos += len(unit) + 1
        prior = -1
        for chunk in chunker.chunk([section]):
            assert chunk.text.startswith(prefix)
            main = chunk.text[len(prefix) :]
            first = stream.index(main, prior + 1)
            prior = first
            j = bisect.bisect_left(starts, first)
            assert starts[j] == first
            pieces = []

            def piece(offset_in_chunk, at, text, chunk=chunk, pieces=pieces):
                line = bisect.bisect_right(offsets, at) - 1
                col = at - offsets[line]
                assert (
                    lines[line][col : col + len(text)]
                    == text
                    == chunk.text[offset_in_chunk : offset_in_chunk + len(text)]
                )
                pieces.append(Piece(offset_in_chunk, offset_in_chunk + len(text), line + 1, col))

            if head:
                piece(0, heading_at, head)
            while j < len(units) and starts[j] < first + len(main):
                start = len(prefix) + starts[j] - first
                piece(start, coords[j], units[j])
                j += 1
            assert pieces[-1].end == len(chunk.text)
            end = 0
            for part in pieces:
                assert not chunk.text[end : part.start].strip()
                end = part.end
            output.append(NativeChunk(name, len(output), chunk.text, head, rev, pieces))
    # Validate normal full-document output independently of the per-section coordinate projection.
    assert [(z.index, z.text, z.heading) for z in output] == [(z.index, z.text, z.heading) for z in original]
    return title, output, extracted.extraction_version, chunker.version


def card(chunk, stop):
    pieces = [p for p in chunk.pieces if p.start < stop]
    if not pieces:
        return "", []
    first, last = pieces[0].line, pieces[-1].line
    citation = f"{chunk.document}:L{first}-L{last}"
    visible = chunk.text[:stop].rstrip()
    sources = []
    for p in pieces:
        end = min(len(visible), p.end)
        if p.start >= end:
            continue
        sources.append(
            dict(
                document=chunk.document,
                start_line=p.line,
                end_line=p.line,
                start_char=p.column,
                end_char=p.column + end - p.start,
                text=chunk.text[p.start : end],
                source_sha256=chunk.revision,
                citation=citation,
            )
        )
    return f"[{citation}]\n" + visible, sources


def pack(chunks, order, budget):
    cards, receipts, chosen = [], [], []
    for i in dict.fromkeys(order):
        c = chunks[i]
        text, parts = card(c, len(c.text))

        def cost(candidate):
            return tokens("\n\n".join([*cards, candidate]))

        clipped = cost(text) > budget
        if clipped:
            lo, hi = 0, len(c.text)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                proposal, _ = card(c, mid)
                if cost(proposal) <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            text, parts = card(c, lo)
            if not parts or (c.heading and len(parts) == 1 and len(c.pieces) > 1):
                break
        assert cost(text) <= budget
        cards.append(text)
        receipts.extend(parts)
        chosen.append(dict(document=c.document, index=c.index, clipped=clipped))
        if clipped:
            break
    result = "\n\n".join(cards)
    return dict(text=result, tokens=tokens(result), sources=receipts, chunks=chosen)


class NativeIndex:
    def __init__(self, chunks, titles, encoder):
        self.chunks = chunks
        self.hybrid = Hybrid([z.document + " | " + titles[z.document] + "\n" + z.text for z in chunks], encoder)

    def packet(self, query, vector, neighbor=False, budget=900):
        scores = self.hybrid.scores(query, vector)
        order = []
        for i in np.argsort(-scores, kind="stable"):
            order.append(i)
            if neighbor:
                adjacent = [
                    j
                    for j in (i - 1, i + 1)
                    if 0 <= j < len(scores) and self.chunks[i].document == self.chunks[j].document
                ]
                if adjacent:
                    order.append(max(adjacent, key=lambda j: scores[j]))
        return pack(self.chunks, order, budget)
