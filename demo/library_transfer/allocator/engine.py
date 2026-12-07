"""Count distinct source units before rendering their texts and location labels."""

import time

from demo.library_transfer.reader.engine import tokens

MAX_UNITS = 10


def _contiguous(left, right, lines):
    line = left["end_line"]
    a, b = left["end_char"], right["start_char"]
    if line == right["start_line"]:
        return a <= b and not lines[line - 1][a:b].strip()
    if right["start_line"] == line + 1:
        return not lines[line - 1][a:].strip() and not lines[line][:b].strip()
    return False


def compact_locations(view, lines):
    """Preserve every returned source slice. The first label names the file for all later ranges in its group."""
    by_doc = {}
    for source in view["sources"]:
        by_doc.setdefault(source["document"], []).append(source)
    rendered = []
    for doc, rows in by_doc.items():
        rows = sorted(rows, key=lambda s: (s["start_line"], s["start_char"]))
        runs = []
        for row in rows:
            if runs and _contiguous(runs[-1][-1], row, lines[doc]):
                runs[-1].append(row)
            else:
                runs.append([row])
        cards = []
        for n, run in enumerate(runs):
            first, last = run[0], run[-1]
            lo, hi = first["start_line"], last["end_line"]
            path = doc + ":" if n == 0 else ""
            location = f"L{lo}" if lo == hi else f"L{lo}-L{hi}"
            if lo == hi:
                body = lines[doc][lo - 1][first["start_char"] : last["end_char"]]
            else:
                parts = [
                    lines[doc][lo - 1][first["start_char"] :],
                    *lines[doc][lo : hi - 1],
                    lines[doc][hi - 1][: last["end_char"]],
                ]
                body = "\n".join(parts)
            cards.append(f"[{path}{location}]\n{body}")
        rendered.append("\n".join(cards))
    text = "\n\n".join(rendered)
    length = tokens(text)
    if length < view["tokens"]:
        return {**view, "text": text, "tokens": length}
    return view


class CompactReader:
    def __init__(self, engine):
        self.engine = engine

    def packet(self, question, budget=900, document=None):
        """Retain at most ten located evidence units, their source dependencies, and a hard rendered-token ceiling."""
        e = self.engine
        if not question.strip() or not 48 <= budget <= 6000:
            raise ValueError("Invalid query or evidence budget")
        if document is not None and document not in e.by_doc:
            raise ValueError("Unknown source document")
        start = time.perf_counter()
        vector = e.encoder.encode([question], cache=False)[0]
        embedded = time.perf_counter()
        raw, _ = e._direct(question, vector)
        rank = e._structured(question, vector, raw)
        groups = []
        for index in rank:
            u = e.units[index]
            if document is not None and u.doc != document:
                continue
            first = e.sections[u.doc, u.section][0]
            heading = [first] if len(groups) < 2 and e.atoms[first].head else []
            headers = sorted({e.dependencies[k] for k in u.keys if k in e.dependencies})
            groups.append(heading + headers + list(u.keys))
            if len(groups) == MAX_UNITS:
                break
        full_locations = e._pack(groups, budget)
        packed = compact_locations(full_locations, e.lines)
        return {
            **packed,
            "retrievalMs": (time.perf_counter() - start) * 1000,
            "queryEmbeddingMs": (embedded - start) * 1000,
            "tokensBeforeCompactingLocations": full_locations["tokens"],
            "availableUnits": len(groups),
        }
