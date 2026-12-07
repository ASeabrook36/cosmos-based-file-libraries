"""Compute the least expensive known complete proof without consulting a retrieval result."""

from dataclasses import dataclass
from itertools import product

import tiktoken

TOK = tiktoken.get_encoding("cl100k_base")
PASSAGE = 190
NEARBY = 425


@dataclass(frozen=True, order=True)
class Span:
    parent: str
    segment: str
    a: int
    b: int


class Geometry:
    def __init__(self, texts):
        self.texts = texts
        self.cache = {}

    def length(self, doc, a, b):
        k = (doc, a, b)
        if k not in self.cache:
            self.cache[k] = len(TOK.encode_ordinary(self.texts[doc][a:b]))
        return self.cache[k]

    def profile(self, proof):
        parents = {s.parent for s in proof}
        segments = {}
        for s in sorted(set(proof)):
            assert 0 <= s.a < s.b <= len(self.texts[s.segment])
            parts = segments.setdefault(s.segment, [])
            if parts and s.a <= parts[-1][1]:
                parts[-1] = (parts[-1][0], max(parts[-1][1], s.b))
            else:
                parts.append((s.a, s.b))
        union = sum(self.length(d, a, b) for d, parts in segments.items() for a, b in parts)
        longest = max((self.length(d, a, b) for d, parts in segments.items() for a, b in parts), default=0)
        width = None
        gap = None
        if len(segments) == 1:
            doc, intervals = next(iter(segments.items()))
            width = self.length(doc, intervals[0][0], intervals[-1][1])
            gap = max(
                (
                    self.length(doc, last, next_)
                    for (_, last), (next_, _) in zip(intervals, intervals[1:], strict=False)
                ),
                default=0,
            )
        return dict(
            documents=len(parents),
            segments=len(segments),
            tokenWidth=width,
            requiredUnionTokens=union,
            longestRequiredTokens=longest,
            largestGapTokens=gap,
            rangeCount=sum(map(len, segments.values())),
            parentIds=sorted(parents),
            ranges=[dict(segment=d, start=a, end=b) for d, ps in segments.items() for a, b in ps],
        )

    def analyze(self, options):
        # One option proves one fact. The chosen options for *all* facts must hold together.
        if not options or any(not ls for ls in options):
            return dict(geometry="unknown", reason="missing whole-fact witness")
        candidates = []
        for sq in product(*options):
            spans = [s for group in sq for s in group]
            if not spans:
                continue
            candidates.append(self.profile(spans))
        if not candidates:
            return dict(geometry="no_external_positive_witness", reason="only history or conditional behavior")
        best_doc = min(x["documents"] for x in candidates)
        single = [x for x in candidates if x["documents"] == 1 and x["tokenWidth"] is not None]
        uncertain = any(x["documents"] == 1 and x["tokenWidth"] is None for x in candidates)
        if single:
            best = min(single, key=lambda x: (x["tokenWidth"], x["requiredUnionTokens"], x["rangeCount"]))
            if best["tokenWidth"] <= PASSAGE:
                kind = "fits_190"
            elif uncertain:
                kind = "within_document_distance_unresolved"
            elif best["tokenWidth"] <= NEARBY:
                kind = "fits_425_only"
            else:
                compact = [
                    x
                    for x in single
                    if x["requiredUnionTokens"] <= NEARBY and x["rangeCount"] > 1 and x["largestGapTokens"] > 0
                ]
                if compact:
                    best = min(compact, key=lambda x: (x["tokenWidth"], x["requiredUnionTokens"]))
                    kind = "separated_within_document"
                else:
                    kind = "over_425_dense_witness"
        elif best_doc > 1:
            best = min(candidates, key=lambda x: (x["documents"], x["requiredUnionTokens"], x["rangeCount"]))
            kind = "multiple_documents"
        else:
            best = min(candidates, key=lambda x: (x["documents"], x["requiredUnionTokens"]))
            kind = "within_document_distance_unresolved"
        return dict(
            geometry=kind,
            minDocuments=best_doc,
            eligibleProofCombinations=len(candidates),
            shortestKnownSingleWindow=min((x["tokenWidth"] for x in single), default=None),
            bestKnownProof=best,
        )
