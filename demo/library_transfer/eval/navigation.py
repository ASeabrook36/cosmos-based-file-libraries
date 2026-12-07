"""One flat file-local ranker, two matched opening menus, and bounded batch reads of original source."""

import bisect
import re
from collections import Counter
from time import perf_counter

from demo.library_transfer.longform.layout import PAGE, title
from demo.library_transfer.reader.engine import Engine, Hybrid, terms, tokens

OPEN = 445
MENU = 445
ITEM = 280
CAP = 900
ARMS = ["passages", "sections"]
ID = re.compile(r"P([0-9]+)\.([0-9]+)\Z")


class NavigationFile(Engine):
    """Build only the shared ordinary hybrid passage index; section boundaries use source text alone."""

    def __init__(self, corpus, document, encoder):
        self.corpus, self.encoder, self.document = corpus, encoder, document
        self.atoms, self.flat, self.units = [], [], []
        self.lines, self.digests, self.by_doc, self.titles, self.sections, self.dependencies = {}, {}, {}, {}, {}, {}
        self._ingest(corpus / document)
        self.flat_index = Hybrid([self.label(document) + "\n" + u.text for u in self.flat], encoder)
        lines = self.lines[document]
        frequency = Counter(x.strip().casefold() for x in lines if x.strip())
        self.heads = []
        for k, atom in enumerate(self.atoms):
            n = atom.line
            full = lines[n - 1]
            txt = full.strip()
            if n == 1 or atom.a != len(full) - len(full.lstrip()) or PAGE.fullmatch(txt):
                continue
            if len(txt) < 65 and frequency[txt.casefold()] >= 6:
                continue
            isolated = (n == 1 or not lines[n - 2].strip()) and (n == len(lines) or not lines[n].strip())
            if title(full, isolated):
                self.heads.append(k)
        self.ends = self.heads[1:] + [len(self.atoms)] if self.heads else []
        self.weight = {h: tokens(self.card_text(range(h, end))) for h, end in zip(self.heads, self.ends, strict=True)}

    def close(self):
        self.flat_index.db.close()

    def card_text(self, ks):
        atom = self.atoms
        return f"[{self.document}:L{atom[ks[0]].line}-L{atom[ks[-1]].line}]\n" + "\n".join(atom[k].text for k in ks)

    def clip(self, k, chars):
        s = self._source(k)
        t = s["text"][:chars]
        if len(s["text"]) > chars and " " in t:
            t = t.rsplit(" ", 1)[0] or t
        return {**s, "text": t, "end_char": s["start_char"] + len(t)}

    def around(self, k, lo, hi, cap, heading=None):
        # Add neighboring original atoms alternately. Compute exact rendered cost before accepting an extension.
        left = right = k

        def body(a, b):
            ids = list(range(a, b + 1))
            return [[heading], ids] if heading is not None and heading < a else [ids]

        def render(a, b):
            return self._pack(body(a, b), cap)

        before = after = True
        while before or after:
            if before:
                before = left > lo
                if before:
                    groups = body(left - 1, right)
                    if tokens("\n\n".join(self.card_text(v) for v in groups)) <= cap:
                        left -= 1
                    else:
                        before = False
            if after:
                after = right < hi
                if after:
                    groups = body(left, right + 1)
                    if tokens("\n\n".join(self.card_text(v) for v in groups)) <= cap:
                        right += 1
                    else:
                        after = False
        return render(left, right)

    def option(self, p, k):
        key = f"P{p}.{k}"
        i = bisect.bisect_right(self.heads, k) - 1
        h = self.heads[i] if i >= 0 else None
        raw = self.around(k, 0, len(self.atoms) - 1, ITEM)
        structure = raw
        if h is not None:
            end = self.ends[i]
            if self.weight[h] <= ITEM:
                structure = self._pack([list(range(h, end))], ITEM)
            else:
                structure = self.around(k, h, end - 1, ITEM, heading=h)
        return dict(id=key, k=k, h=h, end=self.ends[i] if h is not None else None, raw=raw, structure=structure)

    def menu_row(self, o, arm):
        k, h = o["k"], o["h"]
        pv = self.clip(k, 60)
        actual = o["raw"] if arm == "passages" else o["structure"]
        lines = [s["start_line"] for s in actual["sources"]]
        row = f"{o['id']} | hit L{pv['start_line']} | open {actual['tokens']} tokens | "
        src = [pv]
        if arm == "sections" and h is not None:
            heading = self.clip(h, 64)
            row += f"section L{heading['start_line']}-L{self.atoms[o['end'] - 1].line} ({self.weight[h]} tokens): "
            row += f"{heading['text']} | "
            src += [heading]
        else:
            row += f"lines {min(lines)}-{max(lines)} | "
        return row + pv["text"], src

    def ranked(self, q):
        _, order = self._direct(q, self.encoder.encode([q], cache=False)[0])
        return order

    def offer(self, q):
        started = perf_counter()
        order = self.ranked(q)
        opening = self._pack([list(self.flat[p].keys) for p in order], OPEN)
        menus = {a: [] for a in ARMS}
        sources = {a: [] for a in ARMS}
        menu_ids = []
        seen = set()
        words = set(terms(q))
        for p in order:
            u = self.flat[p]
            if len(seen.intersection(u.keys)) > 0.3 * len(u.keys):
                continue
            nonheading = [k for k in u.keys if not self.atoms[k].head] or list(u.keys)
            mid = (u.keys[0] + u.keys[-1]) / 2
            k = max(nonheading, key=lambda k: (len(words.intersection(terms(self.atoms[k].text))), -abs(k - mid)))
            o = self.option(int(p), k)
            pair = {a: self.menu_row(o, a) for a in ARMS}
            if any(tokens("\n".join(menus[a] + [pair[a][0]])) > MENU for a in ARMS):
                break
            for a in ARMS:
                menus[a].append(pair[a][0])
                sources[a].extend(pair[a][1])
            menu_ids.append(o["id"])
            seen.update(u.keys)
            if len(menu_ids) >= 7:
                break
        result = {}
        for a in ARMS:
            menu = "\n".join(menus[a])
            text = opening["text"] + "\n\nRead options\n" + menu
            result[a] = dict(
                text=text,
                tokens=tokens(text),
                sources=opening["sources"] + sources[a],
                opening=opening["text"],
                openingTokens=opening["tokens"],
                menu=menu,
                menuTokens=tokens(menu),
                ids=menu_ids,
                retrievalMs=(perf_counter() - started) * 1000,
            )
            assert result[a]["tokens"] <= CAP
        return result

    def open(self, ids, arm, allowed):
        t = perf_counter()
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 3
            or not all(isinstance(x, str) and x in allowed for x in ids)
        ):
            raise ValueError("Choose one to three offered option IDs")
        if len(set(ids)) != len(ids):
            raise ValueError("Choose each option once")
        all_rows = []
        texts = []
        unit_costs = []
        for idx in ids:
            match = ID.fullmatch(idx)
            p, k = map(int, match.groups())
            if not 0 <= p < len(self.flat) or k not in self.flat[p].keys:
                raise ValueError("Invalid source option")
            option = self.option(p, k)
            card = option["raw"] if arm == "passages" else option["structure"]
            texts.append(card["text"])
            all_rows.extend(card["sources"])
            unit_costs.append(card["tokens"])
        text = "\n\n".join(texts)
        assert max(unit_costs) <= ITEM and tokens(text) <= CAP
        return dict(
            text=text,
            sources=all_rows,
            tokens=tokens(text),
            opened=ids,
            unitCosts=unit_costs,
            retrievalMs=(perf_counter() - t) * 1000,
        )
