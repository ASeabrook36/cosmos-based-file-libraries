"""Return affordable ranked originals directly, skipping selection-screen rendering."""

import numpy as np

from .reader import MAX_READS, OPTION_COUNT, MenuReader, batch_open


class RankedRangeReader(MenuReader):
    def __init__(self, engine, records):
        super().__init__(engine, records)
        # Precompute the same passage-to-range overlap once per revision.
        self.overlaps = [
            np.array(sorted({i for atom in p.keys for i in self.reverse[atom]}), dtype=np.intp) for p in engine.flat
        ]

    def packet(self, query, corpus, cap):
        if not query.strip():
            raise ValueError("Empty question")
        vector = self.engine.encoder.encode([query], cache=False)[0]
        passage_scores, ranked_passages = self.engine._direct(query, vector)
        scores = self.index.scores(query, vector)
        corroboration = np.zeros(len(scores))
        for j in ranked_passages[:24]:
            options = self.overlaps[j]
            corroboration[options] = np.maximum(corroboration[options], passage_scores[j])
        indices = np.argsort(-(0.78 * scores + 0.22 * corroboration), kind="stable")
        seen = []
        affordable = []
        remaining = cap
        for i in indices:
            _, source_keys, _, _, source = self.options[i]
            if any(len(source_keys & prev) / len(source_keys | prev) > 0.72 for prev in seen):
                continue
            seen.append(source_keys)
            price = source["tokens"] + 2
            if price <= remaining:
                affordable.append({"id": f"O{len(seen):02d}", "price": price, "view": source})
                remaining -= price
            if len(affordable) == MAX_READS or len(seen) == OPTION_COUNT:
                break
        return batch_open({"options": affordable}, [r["id"] for r in affordable], corpus, cap)
