"""Produce exact seed/augmented pairs and measure the ranking, payload construction and row-header gaps."""

from time import perf_counter

from .engine import locator


def table_rows(expansion, view):
    e = expansion.engine
    visible = {expansion.keys[locator(r)] for r in view["sources"]}
    rows = {}
    for k in sorted(visible):
        if k not in e.dependencies:
            continue
        row = e.atoms[k]
        h = e.dependencies[k]
        head = e.atoms[h]
        parts = expansion.header_parts[h]
        rows[row.doc, row.line, head.line] = {
            "document": row.doc,
            "rowLine": row.line,
            "headerLine": head.line,
            "entireHeaderVisible": all(i in visible for i in parts),
        }
    return list(rows.values())


def pair(expansion, raw, question, seed_name, budget=900):
    e = expansion.engine
    t0 = perf_counter()
    vector = e.encoder.encode([question], cache=False)[0]
    embedded = perf_counter()
    if seed_name == "structure":
        direct, _ = e._direct(question, vector)
        groups = expansion.groups(question, vector, direct)
        seed_plan = groups
    elif seed_name == "raw_multiscale":
        wide = raw.wide_index.scores(question, vector)
        seed_plan = raw._multiscale(question, vector, wide)
        groups = None
    else:
        raise ValueError("Unknown seed arm")
    ranked = perf_counter()
    seed = e._pack(seed_plan, budget)
    packed = perf_counter()
    if groups is None:
        direct, _ = e._direct(question, vector)
        groups = expansion.groups(question, vector, direct)
    extra_rank = perf_counter()
    grown = expansion.expand_append(seed, groups, budget)
    finished = perf_counter()
    base = {**seed, "queryEmbeddingMs": (embedded - t0) * 1000, "retrievalMs": (packed - t0) * 1000}
    output = {**grown, "queryEmbeddingMs": base["queryEmbeddingMs"], "retrievalMs": (finished - t0) * 1000}
    audit = dict(
        seedRankMs=(ranked - embedded) * 1000,
        seedRenderMs=(packed - ranked) * 1000,
        additionalStructureRankMs=0 if seed_name == "structure" else (extra_rank - packed) * 1000,
        augmentationMs=(finished - extra_rank) * 1000,
        seedRows=table_rows(expansion, seed),
        outputRows=table_rows(expansion, grown),
        identicalText=(grown["text"] == seed["text"]),
    )
    return base, output, audit
