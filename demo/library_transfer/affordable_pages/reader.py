"""Read original coordinates from one fixed passage ranking under matched evidence budgets."""

from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence.reader import Packet, Span

BUDGETS = (900, 1900, 5000)
ARMS = ("flat", "near", "whole")
DEPTH = 128


def positions(order):
    """Stable rank inverse for choosing the stronger adjacent window."""
    inverse = np.empty(len(order), dtype=np.int32)
    inverse[order] = np.arange(len(order), dtype=np.int32)
    return inverse


def render(page_view, coords, order, doc_ids, budget, arm, *, inverse=None):
    if arm not in ARMS or budget <= 0:
        raise ValueError("Unknown reader or invalid evidence budget")
    start = perf_counter()
    packet = Packet(page_view)
    expanded = False
    if len(order) and arm == "whole":
        page, _, _ = coords[order[0]]
        text = page_view[page]["text"]
        if text.strip():
            expanded = packet.add([Span(page, 0, len(text))], budget)
    if arm != "flat" and inverse is None:
        inverse = positions(order)
    for idx in order[:DEPTH]:
        idx = int(idx)
        chosen = [idx]
        if arm != "flat":
            adjacent = [k for k in (idx - 1, idx + 1) if 0 <= k < len(coords) and doc_ids[k] == doc_ids[idx]]
            if adjacent:
                chosen.append(min(adjacent, key=lambda k: inverse[k]))
        for k in chosen:
            page, a, b = coords[k]
            packet.add([Span(page, int(a), int(b))], budget, trim=True)
        if packet.used >= budget - 2:
            break
    return dict(blocks=packet.blocks, tokens=packet.used, expanded=expanded, renderMS=1000 * (perf_counter() - start))
