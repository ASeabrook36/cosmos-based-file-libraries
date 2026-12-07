"""Keep each seeded source slice and append additional complete units when the actual rendering fits."""

from collections import defaultdict

import numpy as np

from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.reader.engine import tokens


def locator(row):
    return row["document"], row["start_line"], row["end_line"], row["start_char"], row["end_char"]


class EvidenceExpansion:
    def __init__(self, engine):
        self.engine = engine
        self.sources = [engine._source(k) for k in range(len(engine.atoms))]
        self.keys = {locator(row): k for k, row in enumerate(self.sources)}
        line_parts = defaultdict(list)
        for k, atom in enumerate(engine.atoms):
            line_parts[atom.doc, atom.line].append(k)
        self.header_parts = {
            header: line_parts[engine.atoms[header].doc, engine.atoms[header].line]
            for header in set(engine.dependencies.values())
        }

    def groups(self, query, vector, direct):
        e = self.engine
        ranked = e._structured(query, vector, direct)
        groups = []
        for pos, i in enumerate(ranked):
            unit = e.units[i]
            first = e.sections[unit.doc, unit.section][0]
            heading = [first] if pos < 2 and e.atoms[first].head else []
            headers = sorted({e.dependencies[k] for k in unit.keys if k in e.dependencies})
            groups.append(heading + headers + list(unit.keys))
        return groups

    def _seed_keys(self, seed, budget):
        if not 48 <= budget <= 6000 or seed["tokens"] != tokens(seed["text"]) or seed["tokens"] > budget:
            raise ValueError("Invalid or over-budget seed")
        selected = set()
        for row in seed["sources"]:
            k = self.keys.get(locator(row))
            if k is None or row["text"] not in seed["text"]:
                raise ValueError("Seed refers to a missing or invisible source slice")
            if row["source_sha256"] != self.sources[k]["source_sha256"] or row["text"] != self.sources[k]["text"]:
                raise ValueError("Stale source slice in seed")
            selected.add(k)
        return selected

    def expand(self, seed, groups, budget=900):
        selected = self._seed_keys(seed, budget)
        best = compact_locations(seed, self.engine.lines)
        seed_size = best["tokens"]
        additions = []
        for group in groups[:48]:
            missing = list(dict.fromkeys(k for k in group if k not in selected))
            if not missing:
                continue
            extra = [self.sources[k] for k in missing]
            extra_text = "\n\n".join(f"[{r['citation']}]\n{r['text']}" for r in extra)
            candidate = best["text"] + "\n\n" + extra_text if best["text"] else extra_text
            view = dict(text=candidate, tokens=tokens(candidate), sources=best["sources"] + extra)
            fit = compact_locations(view, self.engine.lines)
            if fit["tokens"] <= budget:
                best = fit
                selected.update(missing)
                additions.append(missing)
                if budget - best["tokens"] < 4:
                    break
        old = {locator(r) for r in seed["sources"]}
        assert old <= {locator(r) for r in best["sources"]} and best["tokens"] <= budget
        return {
            **best,
            "seedTokens": seed["tokens"],
            "seedAfterLocationCompaction": seed_size,
            "addedSourceSlices": sum(map(len, additions)),
            "addedUnits": len(additions),
        }

    def expand_append(self, seed, groups, budget=900):
        """Append feasible complete groups or fragments and retain their original header dependencies."""
        e = self.engine
        selected = self._seed_keys(seed, budget)
        best = compact_locations(seed, e.lines)
        seed_size = best["tokens"]
        counts = {"header": 0, "unit": 0, "fragment": 0}

        def offer(proposal, kind):
            nonlocal best
            headers = [h for k in proposal if k in e.dependencies for h in self.header_parts[e.dependencies[k]]]
            keys = list(dict.fromkeys(k for k in [*headers, *proposal] if k not in selected))
            if not keys:
                return False
            room = budget - best["tokens"]
            if sum(tokens(e.atoms[k].text) for k in keys) > room + 3:
                return False
            # Cheap upper-cost check on the candidate excerpt avoids repeatedly rendering all seed ranges.
            small = e._pack([keys], 6000)
            extra = compact_locations(small, e.lines)
            if extra["tokens"] > room + 2:
                return False
            value = best["text"] + "\n\n" + extra["text"] if best["text"] else extra["text"]
            size = tokens(value)
            if size > budget:
                return False
            best = {"text": value, "tokens": size, "sources": best["sources"] + [self.sources[k] for k in keys]}
            selected.update(keys)
            counts[kind] += 1
            return True

        for header in sorted({e.dependencies[k] for k in selected if k in e.dependencies}):
            offer(self.header_parts[header], "header")
        for group in groups[:48]:
            offer(group, "unit")
        best = compact_locations(best, e.lines)
        for group in groups[:48]:
            if budget - best["tokens"] < 5:
                break
            for k in group:
                if k in selected or e.atoms[k].head:
                    continue
                proposal = [e.dependencies[k], k] if k in e.dependencies else [k]
                offer(proposal, "fragment")
        best = compact_locations(best, e.lines) if len(best["sources"]) > len(seed["sources"]) else seed
        assert {locator(r) for r in seed["sources"]} <= {locator(r) for r in best["sources"]}
        return {
            **best,
            "seedTokens": seed["tokens"],
            "seedAfterLocationCompaction": seed_size,
            "addedSourceSlices": len(best["sources"]) - len(seed["sources"]),
            "addedUnits": sum(counts.values()),
            "addedGroupKinds": counts,
        }

    def plans(self, query, raw):
        """Build all original-source seeds from one query vector. No generated search or answer text is used."""
        e = self.engine
        vector = e.encoder.encode([query], cache=False)[0]
        direct, _ = e._direct(query, vector)
        additions = self.groups(query, vector, direct)
        wide = raw.wide_index.scores(query, vector)
        return additions, {
            "structure": additions,
            "raw425": [raw.wide[i].keys for i in np.argsort(-wide, kind="stable")],
            "raw_multiscale": raw._multiscale(query, vector, wide),
        }
