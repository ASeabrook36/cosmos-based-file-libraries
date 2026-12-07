"""Ordinary and original-reference source packets for a real technical manual."""

from collections import defaultdict
from time import perf_counter


def visible_ranges(view):
    ranges = defaultdict(list)
    for s in view["sources"]:
        ranges[s["document"], s["start_line"]].append((s["start_char"], s["end_char"]))
    return ranges


def contains(ranges, key, start, end):
    current = start
    for a, b in sorted(ranges[key]):
        if a > current:
            break
        if b > current:
            current = b
    return current >= end


def has_role(manual, ranges, edge):
    return all(
        contains(
            ranges,
            (edge.source, n),
            edge.begin_col if n == edge.start else 0,
            edge.end_col if n == edge.end else len(manual.lines[edge.source][n - 1]),
        )
        for n in range(edge.start, edge.end + 1)
    )


class ReferenceReader:
    def __init__(self, engine, raw, manual):
        self.e, self.raw, self.manual = engine, raw, manual
        self.key = {(a.doc, a.line, a.a, a.b): k for k, a in enumerate(engine.atoms)}
        self.by_line = defaultdict(list)
        self.passages = defaultdict(list)
        for k, a in enumerate(engine.atoms):
            self.by_line[a.doc, a.line].append(k)
        for j, p in enumerate(engine.flat):
            self.passages[p.doc].append(j)

    def packet(self, q, mode):
        start = perf_counter()
        e = self.e
        vector = e.encoder.encode([q], cache=False)[0]
        raw = self.raw
        wide = raw.wide_index.scores(q, vector)
        groups = raw._multiscale(q, vector, wide)
        seed = e._pack(groups, 350)
        keys = [self.key[s["document"], s["start_line"], s["start_char"], s["end_char"]] for s in seed["sources"]]
        seed_groups = [[k for k in block] for block in self.runs(keys)]
        assert all(a in e._pack(seed_groups, 900)["sources"] for a in seed["sources"])
        extra = []
        activated = []
        if mode == "seed_near":
            seen = set(keys)
            for k in keys:
                for d in (-2, -1, 1, 2):
                    j = k + d
                    if 0 <= j < len(e.atoms) and e.atoms[j].doc == e.atoms[k].doc and j not in seen:
                        extra.append([j])
                        seen.add(j)
        if mode == "seed_links":
            ranges = visible_ranges(seed)
            targets = set()
            for k in keys:
                a = e.atoms[k]
                for edge in self.manual.by_line[a.doc, a.line]:
                    identity = (edge.target, edge.first, edge.last)
                    if identity in targets or not has_role(self.manual, ranges, edge):
                        continue
                    targets.add(identity)
                    activated.append(edge)
                    if len(targets) == 2:
                        break
                if len(targets) == 2:
                    break
            if activated:
                scores = e.flat_index.scores(q, vector)
                for edge in activated:
                    intro = [k for n in edge.lead for k in self.by_line[edge.target, n]]
                    extra.append(intro)
                    ranked = sorted(self.passages[edge.target], key=lambda j: -scores[j])
                    for j in ranked:
                        local = [k for k in e.flat[j].keys if edge.first <= e.atoms[k].line <= edge.last]
                        if local:
                            extra.append(local)
                            break
        v = e._pack(seed_groups + extra + groups, 900)
        assert all(s in v["sources"] for s in seed["sources"])
        return v, [(a.source, a.start, a.target, a.first) for a in activated], (perf_counter() - start) * 1000

    def runs(self, keys):
        group = []
        for k in keys:
            if group and (k != group[-1] + 1 or self.e.atoms[k].doc != self.e.atoms[group[-1]].doc):
                yield group
                group = []
            group.append(k)
        if group:
            yield group
