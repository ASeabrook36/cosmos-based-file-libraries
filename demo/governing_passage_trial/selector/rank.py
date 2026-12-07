"""Bounded same-document candidate generation and exact-budget assembly of original source excerpts."""

import hashlib
import math
import re
from collections import Counter

from fli_demo.governing_passages import TOPIC_STOP, count

CUE = re.compile(
    r"\b(?:except|unless|however|only|instead|excluding|excluded|otherwise|despite|notwithstanding|"
    r"means|defined|includes?|appl(?:y|ies)|must|require[ds]?|may not|does not|if|provided that)\b",
    re.I,
)
WORD = re.compile(r"[^\W\d_][\w'-]{1,}", re.UNICODE)


def words(s):
    keys = set()
    for w in WORD.findall(s.casefold()):
        if w not in TOPIC_STOP:
            keys.add(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return keys


def excerpts(text):
    if count(text) <= 135:
        if text.strip():
            yield 0, len(text)
        return
    # Keep authored sentence boundaries where possible. Oversized sentences are left out.
    for match in re.finditer(r".+?(?:[.!?](?=\s+(?:[A-Z“‘(\[]|\*\*))|$)", text):
        a, b = match.span()
        while a < b and text[a].isspace():
            a += 1
        if a < b and count(text[a:b]) <= 135:
            yield a, b


def display(row):
    left = "… " if row["start_char"] else ""
    right = " …" if row.get("right_clipped", row["partial"] and not row["start_char"]) else ""
    return row["citation"] + " | " + left + row["text"] + right


class Index:
    def __init__(self, corpus):
        self.docs = {}
        self.df = Counter()
        self.size = 0
        for path in sorted(corpus.glob("*.md")):
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            headings = {}
            doc = []
            for n, line in enumerate(data.decode().splitlines(), 1):
                h = re.match(r"^(#{1,6})\s+(.+)", line)
                if h:
                    depth = len(h[1])
                    headings = {i: s for i, s in headings.items() if i < depth}
                    headings[depth] = h[2]
                    continue
                if not line.strip() or line.lstrip().startswith(("<a ", "![", "| ---")):
                    continue
                path_text = " / ".join(headings.values())
                for a, b in excerpts(line):
                    row = dict(
                        document=path.name,
                        start_line=n,
                        end_line=n,
                        source_sha256=sha,
                        text=line[a:b],
                        start_char=a,
                        end_char=b,
                        partial=(a > 0 or b < len(line)),
                        right_clipped=b < len(line),
                        citation=f"{path.name}:L{n}-L{n}",
                    )
                    lex = words(row["text"])
                    self.df.update(lex)
                    self.size += 1
                    doc.append((row, lex, words(path_text), path_text))
            self.docs[path.name] = doc

    def candidates(self, question, base):
        q = words(question)
        s = words(" ".join(r["text"] for r in base))
        in_hit = {(r["document"], r["start_line"]) for r in base}
        candidates = []
        for doc in dict.fromkeys(r["document"] for r in base):
            for row, lex, path_words, heading in self.docs[doc]:
                if (doc, row["start_line"]) in in_hit:
                    continue

                def score(terms):
                    return sum(math.log(1 + self.size / (1 + self.df[t])) for t in sorted(terms))

                full = score(lex & q) + 0.32 * score(q & path_words)
                residual = score(lex & (q - s)) + 0.18 * full
                cue = bool(CUE.search(row["text"]))
                bound = (score(lex & s) + 0.35 * full) if cue else 0
                if full > 0 or bound > 0:
                    candidates.append(((full, residual, bound), row, heading))
        order = [sorted(range(len(candidates)), key=lambda i: -candidates[i][0][j]) for j in range(3)]
        seen = {}
        for rank in range(len(candidates)):
            for j in range(3):
                i = order[j][rank]
                if candidates[i][0][j] > 0:
                    seen.setdefault(i, (candidates[i][1], candidates[i][2]))
                if len(seen) == 18:
                    return list(seen.values())
        return list(seen.values())


def assemble(packet, choices):
    near = packet["nearby"]
    base = packet["base"]
    base_lines = near["text"].splitlines()[: len(base)]
    assert len(base_lines) == len(base)
    limit = near["tokens"]

    def trial(chosen):
        rows = list(base) + chosen
        text = "\n".join([*base_lines, *map(display, chosen)])
        n = count(text)
        if n > limit:
            return None
        if n == limit:
            return {"sources": rows, "text": text, "tokens": n}
        occupied = {r["citation"] for r in rows}
        for neighbor in near["sources"][len(base) :]:
            if neighbor["citation"] in occupied:
                continue
            extended = text + "\n" + display(neighbor)
            n = count(extended)
            if n <= limit:
                rows.append(neighbor)
                text = extended
                if n == limit:
                    return {"sources": rows, "text": text, "tokens": n}
                continue
            # Vary only the last physical neighbor; selected source sentences must remain complete.
            for end in range(1, len(neighbor["text"]) + 1):
                partial = {
                    **neighbor,
                    "end_char": neighbor["start_char"] + end,
                    "partial": True,
                    "right_clipped": True,
                    "text": neighbor["text"][:end],
                }
                variant = text + "\n" + display(partial)
                cost = count(variant)
                if cost == limit:
                    return {"sources": rows + [partial], "text": variant, "tokens": cost}
                if cost > limit + 4:
                    break
        return None

    for chosen in (choices, choices[:1], choices[1:2]):
        if chosen and (view := trial(chosen)):
            return view, chosen
    return near, []
