"""Source-verifiable quote sharing across ordinary ranked passages from a revisioned library."""

import hashlib
import re
import zlib
from array import array
from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass

from demo.library_transfer.reader.engine import tokens

WORDS = re.compile(r"\S+")
K, WINDOW = 5, 12
LEGEND = (
    "Quoted words between ⟦N⟧ and ⟦/N⟧ appear verbatim at every ⟦=N⟧ marker with that number. "
    "Each passage cites its own revision."
)
MARK = re.compile(r"⟦(/|=)?([0-9]+)⟧")


@dataclass(frozen=True)
class Passage:
    doc: int
    start: int
    end: int


class SourceIndex:
    def __init__(self, text):
        self.text = text
        self.starts = array("I")
        self.ends = array("I")
        self.keys = array("Q")
        self.revision = hashlib.sha256(text.encode()).hexdigest()
        words, minima = deque(maxlen=K), deque()
        last = -1
        for n, w in enumerate(WORDS.finditer(text)):
            words.append(w.start())
            if len(words) < K:
                continue
            lo, hi = words[0], w.end()
            h = int.from_bytes(hashlib.blake2b(text[lo:hi].encode(), digest_size=8).digest(), "big")
            while minima and minima[-1][0] >= h:
                minima.pop()
            minima.append((h, n, lo, hi))
            while minima[0][1] <= n - WINDOW:
                minima.popleft()
            if n < K + WINDOW - 2 or minima[0][1] == last:
                continue
            h, last, a, b = minima[0]
            self.starts.append(a)
            self.ends.append(b)
            self.keys.append(h)

    def anchors(self, lo, hi):
        for j in range(bisect_left(self.starts, lo), bisect_left(self.starts, hi)):
            if self.ends[j] <= hi:
                yield self.keys[j], self.starts[j], self.ends[j]

    def storage(self):
        raw = [a.tobytes() for a in (self.starts, self.ends, self.keys)]
        return {
            "anchors": len(self.keys),
            "bytes": sum(map(len, raw)),
            "compressedBytes": sum(len(zlib.compress(v)) for v in raw),
        }


def candidates(passages, indexes):
    earlier = defaultdict(list)
    groups = defaultdict(set)
    for i, part in enumerate(passages):
        source = indexes[part.doc]
        previous = []
        covered = {}
        anchors = source.anchors(part.start, part.end)
        for h, lo, hi in anchors:
            for j, a, b in earlier[h]:
                prior = passages[j]
                if prior.doc == part.doc and lo == a:
                    continue
                key = (j, lo - a)
                if covered.get(key, -1) >= hi:
                    continue
                old = indexes[prior.doc].text
                if source.text[lo:hi] != old[a:b]:
                    continue
                left, right = lo, hi
                while (
                    left > part.start
                    and a - (lo - left) > prior.start
                    and source.text[left - 1] == old[a - (lo - left) - 1]
                ):
                    left -= 1
                while right < part.end and b + right - hi < prior.end and source.text[right] == old[b + right - hi]:
                    right += 1
                covered[key] = right
                # Boundaries can fall inside words when one excerpt stops or an original revision changes.
                if (
                    left > 0
                    and not source.text[left - 1].isspace()
                    or a - (lo - left) > 0
                    and not old[a - (lo - left) - 1].isspace()
                ):
                    while left < right and not source.text[left].isspace():
                        left += 1
                if (
                    right < len(source.text)
                    and not source.text[right].isspace()
                    or b + right - hi < len(old)
                    and not old[b + right - hi].isspace()
                ):
                    while right > left and not source.text[right - 1].isspace():
                        right -= 1
                while left < right and source.text[left].isspace():
                    left += 1
                while right > left and source.text[right - 1].isspace():
                    right -= 1
                literal = source.text[left:right]
                if len(literal) < 100 or len(literal.split()) < 24:
                    continue
                start = a + left - lo
                end = b + right - hi
                if prior.doc == part.doc and max(left, start) < min(right, end):
                    continue
                assert literal == old[start:end]
                groups[literal].update(((j, start, end), (i, left, right)))
            previous.append((h, (i, lo, hi)))
        for h, value in previous:
            earlier[h].append(value)
    return groups


def choose(groups):
    used = defaultdict(list)
    chosen = []

    def savings(key):
        return (len(groups[key]) - 1) * len(key)

    for literal in sorted(groups, key=lambda s: (-savings(s), -len(s), s)):
        free = []
        for i, a, b in sorted(groups[literal]):
            if not any(x < b and a < y for x, y in used[i]) and not any(j == i and x < b and a < y for j, x, y in free):
                free.append((i, a, b))
        if len(free) < 2:
            continue
        chosen.append((literal, free))
        for i, a, b in free:
            used[i].append((a, b))
    return chosen


def expand(serialized):
    if not serialized.startswith(LEGEND + "\n\n"):
        return serialized
    body = serialized[len(LEGEND) + 2 :]
    values = {}
    result = []
    pos = 0
    while found := MARK.search(body, pos):
        result.append(body[pos : found.start()])
        action, key = found.groups()
        if action == "=" and key in values:
            result.append(values[key])
            pos = found.end()
        elif action is None and key not in values:
            closer = f"⟦/{key}⟧"
            end = body.index(closer, found.end())
            quoted = body[found.end() : end]
            if MARK.search(quoted):
                raise ValueError("Nested quote markers.")
            result.append(quoted)
            values[key] = quoted
            pos = end + len(closer)
        else:
            raise ValueError("Unbound or invalid quote marker.")
    return "".join(result) + body[pos:]


def render(passages, indexes, headers, *, groups=None):
    heads = [headers[x.doc] + "\n" for x in passages]
    plain = [indexes[x.doc].text[x.start : x.end] for x in passages]
    ordinary = "\n\n".join(h + s for h, s in zip(heads, plain, strict=True))
    if "⟦" in ordinary or "⟧" in ordinary:
        return ordinary, ordinary, ordinary, []
    selected = choose(candidates(passages, indexes) if groups is None else groups)
    if not selected:
        return ordinary, ordinary, ordinary, []
    # Number quotes in first-visible order so aliases always point backwards.
    selected.sort(key=lambda v: v[1][0])
    locations = defaultdict(list)
    for n, (_, occ) in enumerate(selected, 1):
        for rank, (i, a, b) in enumerate(occ):
            locations[i].append((a, b, n, rank == 0))
    compact, drop = [], []
    for i, (s, head) in enumerate(zip(plain, heads, strict=True)):
        composed, short = [head], [head]
        last = 0
        for a, b, n, first in sorted(locations[i]):
            lo, hi = a - passages[i].start, b - passages[i].start
            composed.extend((s[last:lo], f"⟦{n}⟧" + s[lo:hi] + f"⟦/{n}⟧" if first else f"⟦={n}⟧"))
            short.extend((s[last:lo], s[lo:hi] if first else "[…]"))
            last = hi
        compact.append("".join(composed) + s[last:])
        drop.append("".join(short) + s[last:])
    output = LEGEND + "\n\n" + "\n\n".join(compact)
    assert expand(output) == ordinary
    if tokens(output) >= tokens(ordinary):
        return ordinary, ordinary, ordinary, []
    return ordinary, output, "\n\n".join(drop), [dict(key=n, occurrences=v[1]) for n, v in enumerate(selected, 1)]
