"""Choose among equally priced source ranges and open several in a single verified read."""

import hashlib
from collections import defaultdict
from time import perf_counter

import numpy as np

from demo.library_transfer.reader.engine import TOK, Hybrid, terms, tokens, windows

OPTION_COUNT = 18
MAX_READS = 6
BUDGET = 900
PREVIEW = 38


def short(text, n):
    ids = TOK.encode_ordinary(text)[:n]
    return b"".join(TOK.decode_single_token_bytes(i) for i in ids).decode("utf-8", errors="ignore")


def descriptions(note, source, query_words):
    # Choose a query-matching literal excerpt. Ties prefer the first source line or sentence.
    blocks = [line[i : i + 540] for line in source.splitlines() for i in range(0, len(line), 420)]
    literal = max(blocks, key=lambda s: len(query_words & set(terms(short(s, PREVIEW)))))
    target = min(PREVIEW, tokens(literal), tokens(note))
    while target > 0:
        p, n = short(literal, target), short(note, target)
        if tokens(p) == tokens(n):
            return p, n
        target -= 1
    return "", ""


class MenuReader:
    def __init__(self, engine, records):
        self.engine = engine
        by_line = defaultdict(list)
        for k, a in enumerate(engine.atoms):
            by_line[a.doc, a.line].append(k)
        groups = {}
        for r in records:
            d, lo, hi = r["document"], r["start_line"], r["end_line"]
            if d not in engine.digests or r["source_sha256"] != engine.digests[d]:
                raise ValueError("Catalogue points to an unknown revision")
            if not 1 <= lo <= hi <= len(engine.lines[d]):
                raise ValueError("Catalogue range exceeds original document")
            keys = [k for n in range(lo, hi + 1) for k in by_line[d, n]]
            for span in windows(keys, engine.atoms, 150, 28):
                entry = groups.setdefault(tuple(span), [])
                if r["text"] not in entry:
                    entry.append(r["text"])
        if not groups:
            raise ValueError("No located catalogue entries")
        self.options = []
        strings = []
        self.reverse = defaultdict(list)
        for i, (keys, notes) in enumerate(groups.items()):
            first = engine.atoms[keys[0]]
            source = "\n".join(engine.atoms[k].text for k in keys)
            packet = engine._pack([keys], 6000)
            assert len(packet["sources"]) == len(keys)
            self.options.append((keys, set(keys), notes, source, packet))
            strings.append(engine.label(first.doc) + "\n" + " ".join(notes[:2]) + "\n" + source)
            for k in keys:
                self.reverse[k].append(i)
        self.index = Hybrid(strings, engine.encoder)

    def menu(self, question):
        if not question.strip():
            raise ValueError("Empty question")
        e = self.engine
        start = perf_counter()
        vector = e.encoder.encode([question], cache=False)[0]
        raw, ranked = e._direct(question, vector)
        score = self.index.scores(question, vector)
        corroboration = np.zeros(len(score))
        for j in ranked[:24]:
            for atom in e.flat[j].keys:
                for i in self.reverse[atom]:
                    corroboration[i] = max(corroboration[i], raw[j])
        ranks = np.argsort(-(0.78 * score + 0.22 * corroboration), kind="stable")
        selected = []
        seen = []
        qterms = set(terms(question))
        for i in ranks:
            keys, keyset, notes, source, packet = self.options[i]
            if any(len(keyset & prev) / len(keyset | prev) > 0.72 for prev in seen):
                continue
            note = max(notes, key=lambda s: len(qterms & set(terms(s))))
            preview, description = descriptions(note, source, qterms)
            first, last = e.atoms[keys[0]], e.atoms[keys[-1]]
            selected.append(
                {
                    "id": f"O{len(selected) + 1:02d}",
                    "document": first.doc,
                    "location": f"{first.doc}:L{first.line}-L{last.line}",
                    "price": packet["tokens"] + 2,
                    "preview": preview,
                    "description": description,
                    "view": packet,
                }
            )
            seen.append(keyset)
            if len(selected) == OPTION_COUNT:
                break
        return {"options": selected, "searchMs": (perf_counter() - start) * 1000}

    def close(self):
        self.index.db.close()


def render_menu(menu, mode):
    if mode not in ("preview", "description"):
        raise ValueError("Unknown menu presentation")
    return "\n".join(f"{o['id']} | {o['location']} | {o['price']} tokens | {o[mode]}" for o in menu["options"])


def batch_open(menu, choices, corpus, budget=BUDGET):
    """One batch. Validate requested snapshots before returning any original text."""
    if not isinstance(choices, list) or not all(isinstance(z, str) for z in choices) or not 48 <= budget <= 6000:
        raise ValueError("Invalid source selection")
    options = {o["id"]: o for o in menu["options"]}
    selected, rejected, views = [], [], []
    sum_cost = 0
    for choice in choices:
        opt = options.get(choice)
        if not opt or choice in selected or len(selected) >= MAX_READS or sum_cost + opt["price"] > budget:
            rejected.append(choice)
            continue
        selected.append(choice)
        sum_cost += opt["price"]
        views.append(opt["view"])
    docs = {}
    unique = {}
    for v in views:
        checked = []
        for s in v["sources"]:
            doc = s["document"]
            if doc not in docs:
                path = (corpus / doc).resolve()
                if not path.is_relative_to(corpus.resolve()):
                    raise ValueError("Unknown source path")
                data = path.read_bytes()
                docs[doc] = hashlib.sha256(data).hexdigest(), data.decode("utf-8-sig").splitlines()
            digest, lines = docs[doc]
            if digest != s["source_sha256"]:
                raise ValueError("Source revision changed")
            n, lo, hi = s["start_line"], s["start_char"], s["end_char"]
            if n != s["end_line"] or not 1 <= n <= len(lines) or not 0 <= lo < hi <= len(lines[n - 1]):
                raise ValueError("Invalid source range")
            original = lines[n - 1][lo:hi]
            if original != s["text"]:
                raise ValueError("Stored excerpt differs from its source")
            checked.append(original)
            unique[doc, s["start_line"], s["start_char"], s["end_char"]] = s
        first, last = v["sources"][0], v["sources"][-1]
        canonical = f"[{first['document']}:L{first['start_line']}-L{last['end_line']}]\n" + "\n".join(checked)
        if v["text"] != canonical or v["tokens"] != tokens(canonical):
            raise ValueError("Stored range rendering differs from its source")
    text = "\n\n".join(v["text"] for v in views)
    size = tokens(text)
    assert size <= sum_cost and size <= budget
    return {
        "text": text,
        "tokens": size,
        "sources": list(unique.values()),
        "selected": selected,
        "rejected": rejected,
        "sumPrices": sum_cost,
    }
