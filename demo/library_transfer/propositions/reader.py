"""Rank search-only propositions and return exact original subspans that jointly establish them."""

import time
from collections import defaultdict

import numpy as np

from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.reader.engine import Hybrid, tokens


def render(sources, lines):
    cards = [f"[{s['citation']}]\n{s['text']}" for s in sources]
    text = "\n\n".join(cards)
    return compact_locations({"text": text, "tokens": tokens(text), "sources": sources}, lines)


class ProofIndex:
    def __init__(self, e, entries):
        self.engine = e
        self.proofs = []
        search = []
        words = []
        self.parents = []
        by_line = defaultdict(list)
        for i, w in enumerate(e.flat):
            for k in w.keys:
                a = e.atoms[k]
                by_line[a.doc, a.line].append((a.a, a.b, i))
        for entry in entries:
            doc = entry["document"]
            if doc not in e.digests:
                continue
            if e.digests[doc] != entry["revision"]:
                raise ValueError("Stale proposition index")
            refs = []
            parent = set()
            for span in entry["spans"]:
                line, lo, hi = span["line"], span["start"], span["end"]
                if not 1 <= line <= len(e.lines[doc]) or not 0 <= lo < hi <= len(e.lines[doc][line - 1]):
                    raise ValueError("Invalid source address")
                quote = e.lines[doc][line - 1][lo:hi]
                if quote != span["text"]:
                    raise ValueError("Mismatched original quote")
                parent.update(i for a, b, i in by_line[doc, line] if a < hi and b > lo)
                refs.append(
                    dict(
                        document=doc,
                        start_line=line,
                        end_line=line,
                        start_char=lo,
                        end_char=hi,
                        text=quote,
                        citation=f"{doc}:L{line}-L{line}",
                        source_sha256=e.digests[doc],
                    )
                )
            self.parents.append(sorted(parent))
            self.proofs.append(refs)
            search.append(e.titles[doc] + "\n" + entry["query"] + "\n" + entry["claim"])
            words.append(e.titles[doc] + "\n" + " ".join(p["text"] for p in refs))
        self.search = Hybrid(search, e.encoder) if search else None
        self.words = Hybrid(words, e.encoder) if words else None

    def packet(self, query, mode, cap=900):
        e = self.engine
        begin = time.perf_counter()
        vector = e.encoder.encode([query], cache=False)[0]
        embed = time.perf_counter()
        raw, flat = e._direct(query, vector)
        order = []
        if self.search:
            first = self.search.scores(query, vector)
            second = self.words.scores(query, vector)
            local = np.array([max((raw[i] for i in p), default=0) for p in self.parents])
            rank = 0.56 * first + 0.17 * second + 0.27 * local
            order = np.argsort(-rank, kind="stable")[:32]
        ranked_groups = [self.proofs[i] for i in order]
        windows = [[e._source(k) for k in e.flat[i].keys] for i in flat[:18]]
        if mode == "proof":
            groups = ranked_groups + windows
        elif mode == "anchor":
            groups = windows[:1] + ranked_groups + windows[1:]
        elif mode == "mix":
            groups = []
            for i in range(0, len(ranked_groups), 3):
                groups += ranked_groups[i : i + 3]
                if i // 3 < len(windows):
                    groups.append(windows[i // 3])
            groups += windows
        else:
            raise ValueError("Unknown evidence selection mode")
        # Charge for exact locations in every pack. Preserve all newly required fragments of each proposition together.
        kept = []
        view = render([], e.lines)
        ranges = defaultdict(list)
        for group in groups:
            extra = []
            for s in group:
                key = s["document"], s["start_line"]
                if any(a <= s["start_char"] and s["end_char"] <= b for a, b in ranges[key]):
                    continue
                extra.append(s)
            if not extra:
                continue
            test = render(kept + extra, e.lines)
            if test["tokens"] > cap:
                continue
            kept += extra
            view = test
            for s in extra:
                ranges[s["document"], s["start_line"]].append((s["start_char"], s["end_char"]))
            if cap - view["tokens"] < 18:
                break
        return {**view, "retrievalMs": (time.perf_counter() - begin) * 1000, "queryEmbeddingMs": (embed - begin) * 1000}

    def close(self):
        if self.search:
            self.search.db.close()
            self.words.db.close()
