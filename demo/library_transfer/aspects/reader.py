"""Split explicit questions, batch their searches and reserve room for more than one evidence target."""

import re
import time
from itertools import zip_longest

import numpy as np

from demo.library_transfer.reader.engine import BUDGET, tokens

ARMS = ("flat", "nearby", "structure")
# Coordinating a new interrogative or asking a new question indicates a separate information need.
WH = r"(?:what|which|how|why|when|where|who(?:m|se)?)"
NEW = rf"(?:{WH}|is|are|can|could|did|do|does|was|were|should|would|will|give|explain|describe|identify|trace)\b"
BOUNDARY = re.compile(rf"(?:\?\s+(?=\w)|(?:,?\s+and\s+)(?={WH}\b)|;\s*(?={NEW}))", re.I)
INTERROGATIVE = re.compile(rf"\b{NEW}", re.I)
YEAR_PAIR = re.compile(r"\b((?:19|20)\d{2})\s+(?:and|versus|vs\.?)\s+((?:19|20)\d{2})\b", re.I)
TIME_RANGE = re.compile(r"\b(?:between|from|until|through|during|over|since|before|after)\s*$", re.I)
OPTIONS = re.compile(r"\([Aa]\)\s.+?\([Bb]\)\s", re.S)
QUOTE = re.compile(r""""[^"\n]+"|“[^”\n]+”|(?<!\w)'[^'\n]+'(?!\w)""")
WORD = re.compile(r"[^\W_]+", re.UNICODE)


def split_aspects(body):
    """Return 2–3 query components or an empty tuple. Hyphenated names and lists are left intact."""
    if "?" not in body or OPTIONS.search(body):
        return ()
    masked = QUOTE.sub(lambda m: "_" * len(m[0]), body)
    boundaries = [
        m
        for m in BOUNDARY.finditer(masked)
        if not ("and" in m.group().casefold() and re.search(rf"\b{WH}\s*$", masked[: m.start()], re.I))
    ]
    if boundaries:
        # More expansion would make the token allocation too thin. Preserve the full query instead.
        if len(boundaries) > 2:
            return ()
        parts, cursor = [], 0
        for end, next_start in [(m.start(), m.end()) for m in boundaries] + [(len(body), len(body))]:
            part = body[cursor:end].strip(" ,;.?!")
            gate = masked[cursor:end]
            if len(WORD.findall(gate)) < 3 or not INTERROGATIVE.search(gate):
                return ()
            parts.append(part + "?")
            cursor = next_start
        return tuple(parts)
    # Explicit requests for two separate years can need evidence from different editions.
    pairs = list(YEAR_PAIR.finditer(masked))
    if len(pairs) == 1:
        m = pairs[0]
        if not TIME_RANGE.search(masked[: m.start()]) and m[1] != m[2]:
            return tuple(body[: m.start()] + year + body[m.end() :] for year in m.groups())
    return ()


def plan(question, titles):
    scope = ""
    if question.startswith("Source: "):
        matches = ("Source: " + t + ". " for t in titles)
        scope = max((s for s in matches if question.startswith(s)), key=len, default="")
        if not scope:
            return ()
    return tuple(scope + part for part in split_aspects(question[len(scope) :]))


def mix_ranks(whole, focused):
    """Focus on one slot while keeping the full question as a disambiguation prior."""
    score = np.empty(len(whole))
    denominator = 12.0 + np.arange(len(whole))
    score[whole] = 0.35 / denominator
    score[focused] += 1.0 / denominator
    return np.argsort(-score, kind="stable")


def groups(engine, indices, arm, document):
    emitted = 0
    for idx in indices:
        if arm == "structure":
            unit = engine.units[idx]
            if document is not None and unit.doc != document:
                continue
            first = engine.sections[unit.doc, unit.section][0]
            heading = [first] if emitted < 2 and engine.atoms[first].head else []
            headers = sorted({engine.dependencies[k] for k in unit.keys if k in engine.dependencies})
            yield heading + headers + list(unit.keys)
        else:
            unit = engine.flat[idx]
            if document is not None and unit.doc != document:
                continue
            if arm == "flat":
                yield list(unit.keys)
            else:
                doc_ids = engine.by_doc[unit.doc]
                yield list(range(max(doc_ids[0], unit.keys[0] - 2), min(doc_ids[-1], unit.keys[-1] + 2) + 1))
        emitted += 1


def packed_groups(seed, lanes):
    yield seed
    for step in zip_longest(*lanes):
        yield from (group for group in step if group is not None)


def aspect_packet(engine, question, arm="structure", budget=BUDGET, document=None):
    if arm not in ARMS or not question.strip() or not 48 <= budget <= 6000:
        raise ValueError("Invalid aspect arm, query or evidence budget")
    if document is not None and document not in engine.by_doc:
        raise ValueError("Unknown source document")
    start = time.perf_counter()
    facets = plan(question, engine.titles.values())
    if not facets:
        # The candidate and flat control preserve the identical strong hybrid passage for ordinary questions.
        base = "nearby" if arm == "nearby" else "flat"
        packet = engine.packet(question, base, budget, document=document)
        return {
            **packet,
            "retrievalMs": (time.perf_counter() - start) * 1000,
            "aspectQueries": [],
            "queryCount": 1,
            "searchInputTokens": tokens(question),
            "clientCalls": 1,
        }
    queries = (question, *facets)
    vectors = engine.encoder.encode(queries, cache=False)
    embedded = time.perf_counter()
    rankings, full_flat = [], None
    for q, vec in zip(queries, vectors, strict=True):
        raw, flat_rank = engine._direct(q, vec)
        if full_flat is None:
            full_flat = flat_rank
        rankings.append(engine._structured(q, vec, raw) if arm == "structure" else flat_rank)
    seed = next(groups(engine, full_flat, "flat", document))
    lanes = [groups(engine, mix_ranks(rankings[0], rank), arm, document) for rank in rankings[1:]]
    packet = engine._pack(packed_groups(seed, lanes), budget)
    return {
        **packet,
        "retrievalMs": (time.perf_counter() - start) * 1000,
        "queryEmbeddingMs": (embedded - start) * 1000,
        "aspectQueries": list(facets),
        "queryCount": len(queries),
        "searchInputTokens": sum(map(tokens, queries)),
        "clientCalls": 1,
    }
