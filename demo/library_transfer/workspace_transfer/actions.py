"""Offer reading and native operations on the same initial hits in an unfamiliar library."""

import re

from demo.library_transfer.claim_evidence.reader import Span
from demo.library_transfer.mixed_operations.reader import wire
from demo.library_transfer.reader.engine import terms, tokens
from demo.library_transfer.workspace_build.fast_packet import FastPacket

from .operations import digest, norm, reopen
from .reader import CAP, display, render

INITIAL = 600
ADVERTISED = 3
COMMON = ("finish", "nearby", "whole")
EXTRA = ("context", "calculate")
OPS = ("countRows", "countDistinct", "lookup", "sum", "avg", "min", "max", "argmin", "argmax")


def schema(special):
    props = dict(
        action={"type": "string", "enum": list(COMMON + (EXTRA if special else ()))},
        hit={"type": "integer", "minimum": 0, "maximum": 3},
        status={"type": "string", "enum": ["answered", "insufficient"]},
        answer={"type": "string"},
        citations={"type": "array", "items": {"type": "string"}},
    )
    if special:
        props.update(
            op={"type": "string", "enum": ["none", *OPS]},
            column={"type": "integer"},
            orderBy={"type": "integer"},
            filterColumn={"type": "integer"},
            equals={"type": "string"},
        )
    return dict(type="object", properties=props, required=list(props), additionalProperties=False)


def first_hits(lib, packet):
    seen = set()
    hits = []
    for block in packet["blocks"]:
        d, a, b = block[0]
        if d not in seen:
            hits.append(Span(d, a, b))
            seen.add(d)
        if len(hits) == ADVERTISED:
            break
    return hits


def qualified_grid(catalog, hit, q):
    available = [g for g in catalog.grids if g.document == hit.doc and not g.ambiguous_formula and len(g.headers) <= 25]
    if not available:
        return None
    mentions = catalog.mentions(q)
    scoped = {(norm(s)) for s, _ in catalog.sheets[hit.doc] if norm(s) in mentions}
    if scoped:
        available = [g for g in available if norm(g.sheet) in scoped]

    def position(g):
        bounds = list(g.operands.values())
        if not bounds:
            return 0
        first, last = min(a for a, b in bounds), max(b for a, b in bounds)
        return int(hit.start < last and first < hit.end)

    scored = [((position(g), sum(norm(h) in mentions for h in g.headers)), i, g) for i, g in enumerate(available)]
    if not scored:
        return None
    score = max(k for k, i, g in scored)
    winners = [g for k, i, g in scored if k == score]
    if len(winners) != 1:
        return None
    return winners[0]


def menu(lib, catalog, q, hits, special):
    offers = []
    bindings = []
    words = set(terms(q))
    for n, s in enumerate(hits, 1):
        doc = lib.docs[s.doc]
        actions = ["nearby"]
        # Both menus advertise the same bounded whole-original control.
        if len(doc["text"]) <= 6000 and tokens(doc["text"]) <= 1050:
            actions.append("whole")
        item = dict(hit=n, path=doc["title"], actions=actions)
        j = None
        grid = None
        if special:
            j = lib.pick(s, words)
            if j is not None:
                a = doc["atoms"][j]
                if a["context"] or a.get("references") or a["kind"] in ("cell", "table_header"):
                    actions.append("context")
            grid = qualified_grid(catalog, s, norm(q))
            if grid:
                details = dict(worksheet=grid.sheet, fields={str(i): k for i, k in enumerate(grid.headers)})
                if tokens(wire(details)) <= 220:
                    actions.append("calculate")
                    item.update(details)
                else:
                    grid = None
        offers.append(item)
        bindings.append((s, j, grid))
    return offers, bindings


def opening(lib, first):
    p = FastPacket(lib.docs)
    for s in first:
        p.add([s], min(INITIAL, p.used + INITIAL // len(first)), trim=True)
    return render(lib.docs, p.blocks)


def instructions(special):
    text = (
        "Use only the supplied original workspace evidence. Select ONE listed action on its numbered hit, "
        "or finish with a cited answer. A source path can support its own identity. For finish use hit 0, status "
        "answered or insufficient, answer, and printed citation handles. For another action use that hit number, "
        "an empty answer and empty citations. Nearby opens surrounding passages. Whole opens the original file."
    )
    if special:
        text += (
            " Context opens the governing row and headers or text and its heading. Calculate operates over all records "
            "of the offered worksheet. Use its zero-based field numbers. countRows counts rows; lookup returns a "
            "unique field after filtering; argmax/argmin returns column at extreme orderBy. Select filterColumn and "
            "equals for an exact condition, or -1 and an empty string for no condition. "
            "Use op none and -1 for unused fields."
        )
    return text + " Return JSON."


def decision_context(lib, catalog, q, base, special):
    hits = first_hits(lib, base)
    original, sources = opening(lib, hits)
    offers, bindings = menu(lib, catalog, q, hits, special)
    view = original + "\n\nAvailable reads\n" + wire(offers)
    assert tokens(view) < CAP
    return dict(view=view, sources=sources, offers=offers, bindings=bindings, source=original)


def execute_action(lib, catalog, ctx, decision, q):
    i = decision.get("hit", 0) - 1
    if not 0 <= i < len(ctx["offers"]) or decision.get("action") not in ctx["offers"][i]["actions"]:
        return "", [], False
    kind = decision["action"]
    s, j, g = ctx["bindings"][i]
    doc = lib.docs[s.doc]
    space = CAP - tokens(ctx["view"]) - 6
    if space < 15:
        return "", [], False
    if kind == "calculate":
        op = decision.get("op")
        if op not in OPS or g is None:
            return "", [], False
        expr = {"op": op}
        if op != "countRows":
            expr["column"] = decision["column"]
        if op in ("argmin", "argmax"):
            expr["orderBy"] = decision["orderBy"]
        if decision["filterColumn"] >= 0:
            expr["filters"] = [dict(column=decision["filterColumn"], operator="eq", value=decision["equals"])]
        elif decision["equals"]:
            return "", [], False
        result = catalog.evaluate_plan(g, expr)
        if not result:
            return "", [], False
        reopen(catalog, result)
        msg = display(result, doc)
        if tokens(msg) > space:
            return "", [], False
        return (
            msg,
            [
                dict(
                    citation="V1",
                    document=doc["id"],
                    path=doc["title"],
                    revision=doc["revision"],
                    proof=result["proof"],
                    proofSHA256=digest(result["proof"]),
                )
            ],
            True,
        )
    p = FastPacket(lib.docs)
    if kind == "context":
        if j is None or not lib.bundle(p, s.doc, j, space, []):
            return "", [], False
    elif kind == "whole":
        if not p.add([Span(s.doc, 0, len(doc["text"]))], space):
            return "", [], False
    else:
        ranges = lib.spans[190]
        # The ordinary hit may be cropped. Its containing passage and immediate physical neighbors are available.
        ids = [k for k, v in enumerate(ranges) if v.doc == s.doc and v.start <= s.start < v.end]
        if not ids:
            return "", [], False
        k = min(ids, key=lambda k: abs(ranges[k].start - s.start))
        for k2 in (k, k - 1, k + 1):
            if 0 <= k2 < len(ranges) and ranges[k2].doc == s.doc:
                p.add([ranges[k2]], space, trim=True)
    text, sources = render(lib.docs, p.blocks)
    # The opening keeps its S handles when the client receives the second turn.
    offset = len(ctx["sources"])
    text = re.sub(r"(?:^|(?<=\n\n))\[S(\d+)\](?= )", lambda m: f"[S{offset + int(m[1])}]", text)
    for source in sources:
        source["citation"] = "S" + str(offset + int(source["citation"][1:]))
    if tokens(ctx["view"] + "\n\n" + text) > CAP:
        return "", [], False
    return text, sources, bool(sources)
