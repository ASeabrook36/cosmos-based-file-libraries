"""Source-preserving crops of a previously ranked 500-token production chunk."""

from demo.library_transfer.reader.engine import slices, terms, tokens

from .engine import NativeChunk, Piece


def crop(chunk, query, mode, limit=425):
    if tokens(chunk.text) <= limit:
        return chunk
    prefix = chunk.heading + "\n" if chunk.heading else ""
    body = chunk.pieces[1:] if prefix else chunk.pieces
    candidates = []
    for p in body:
        value = chunk.text[p.start : p.end]
        if tokens(value) <= 110:
            candidates.append((p.start, p.end))
        else:
            candidates.extend((p.start + a, p.start + b) for a, b in slices(value))
    if not candidates:
        return chunk
    query_words = set(terms(query))
    best = None
    for i, (lo, _) in enumerate(candidates):
        hi = None
        for _, end in candidates[i:]:
            if tokens(prefix + chunk.text[lo:end]) > limit:
                break
            hi = end
        if hi is None:
            continue
        text = prefix + chunk.text[lo:hi]
        key = (len(query_words.intersection(terms(chunk.text[lo:hi]))), tokens(text), -lo)
        if best is None or key > best[0]:
            best = (key, lo, hi, text)
        if mode == "leading":
            break
    if best is None:
        raise ValueError("No original body fragment fit the crop.")
    _, lo, hi, text = best
    pieces = [chunk.pieces[0]] if prefix else []
    for p in body:
        a, b = max(lo, p.start), min(hi, p.end)
        if a < b:
            start = len(prefix) + a - lo
            pieces.append(Piece(start, start + b - a, p.line, p.column + a - p.start))
            assert text[start : start + b - a] == chunk.text[a:b]
    assert tokens(text) <= limit and pieces[-1].end == len(text)
    return NativeChunk(chunk.document, chunk.index, text, chunk.heading, chunk.revision, pieces)


class Crops:
    def __init__(self, chunks, query, mode):
        self.chunks = chunks
        self.query = query
        self.mode = mode
        self.cache = {}

    def __getitem__(self, i):
        if i not in self.cache:
            self.cache[i] = crop(self.chunks[i], self.query, self.mode)
        return self.cache[i]
