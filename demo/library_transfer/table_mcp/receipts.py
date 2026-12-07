"""Validate a typed request, then expose its original operands through one bounded, reopenable receipt."""

import base64
import binascii
import hashlib
import json
import re
from decimal import DecimalException, localcontext

from demo.library_transfer.verified_table_ops import operation as core


def wire(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def validate(table, plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("op"), str) or plan["op"] not in core.OP:
        raise ValueError("Expected a supported table operation")
    op = plan["op"]
    fields = {"op", "filters"}
    if op != "countRows":
        fields.add("column")
    if op in ("argmin", "argmax"):
        fields.add("orderBy")
    if op == "difference":
        fields.add("rightFilters")
    if op == "nth":
        fields.add("index")
    if set(plan) - fields:
        raise ValueError("Unexpected option for this operation")
    columns = set()
    for key in ("filters", "rightFilters"):
        preds = plan.get(key, [])
        if not isinstance(preds, list) or len(preds) > 4:
            raise ValueError("Use at most four predicates per side")
        for p in preds:
            if (
                not isinstance(p, dict)
                or set(p) != {"column", "operator", "value"}
                or type(p["column"]) is not int
                or not isinstance(p["operator"], str)
                or not isinstance(p["value"], str)
                or not 1 <= len(p["value"].encode()) <= 128
            ):
                raise ValueError("A filter requires a source column, operator, and bounded literal value")
            columns.add(p["column"])
    if not core.validate(table.data, plan):
        raise ValueError("Invalid source column or typed expression")
    columns.update(plan[k] for k in ("column", "orderBy") if k in plan)
    if set(table.formats) & columns:
        raise ValueError("Requested Excel column uses a numeric presentation format unsupported for calculation")
    if len(wire(plan).encode()) > 1800:
        raise ValueError("Expression exceeds the reader limit")


def describe(t, p):
    a = {"op": p["op"]}
    for k in ("column", "orderBy"):
        if k in p:
            a[k] = t.head[p[k]]
    if "index" in p:
        a["index"] = p["index"]
    for k in ("filters", "rightFilters"):
        if p.get(k):
            a[k] = [dict(column=t.head[f["column"]], operator=f["operator"], value=f["value"]) for f in p[k]]
    return a


def encode_ref(t, p, receipt_digest):
    # The plan is intentionally carried in the shareable handle so an identical reinstallation can reopen it.
    data = base64.urlsafe_b64encode(wire(p).encode()).decode().rstrip("=")
    return f"c1.{t.id}.{data}.{receipt_digest}"


def decode_ref(value):
    if not isinstance(value, str) or len(value) > 2700:
        raise ValueError("Malformed calculation receipt")
    m = re.fullmatch(r"c1\.(t\.[a-f0-9]{32})\.([a-zA-Z0-9_-]+)\.([a-f0-9]{64})", value)
    if not m:
        raise ValueError("Malformed calculation receipt")
    token = m[2]
    try:
        plan = json.loads(base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True))
    except (ValueError, UnicodeError, binascii.Error) as err:
        raise ValueError("Unreadable calculation expression") from err
    return m[1], plan, m[3]


def evaluate(t, p):
    validate(t, p)
    # Keep exact arithmetic for supported decimal literals and explicitly reject extreme magnitudes.
    if any(len(n.group()) > 70 for row in t.rows for value in row for n in re.finditer(r"[0-9][0-9,.]*", value)):
        raise ValueError("Source magnitude exceeds the supported literal precision")
    # Bare inequality operands compare a single original unit only.
    for predicate in p.get("filters", []) + p.get("rightFilters", []):
        if predicate["operator"] in {"lt", "lte", "gt", "gte"}:
            col = predicate["column"]
            units = {n[1] for row in t.rows if (n := core.number(row[col])) is not None}
            if len(units) > 1:
                raise ValueError("Numeric predicate mixes distinct source units")
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            outcome = core.execute(t.data, p)
    except DecimalException as err:
        raise ValueError("Unsupported decimal arithmetic") from err
    if not outcome.get("certificate") or not outcome.get("receipt", {}).get("coverageComplete"):
        raise ValueError(outcome["reason"])
    proof = outcome["receipt"]
    n = len(t.rows)
    if proof["inspectedRows"] != list(range(2, n + 2)):
        raise ValueError("Partial row coverage")
    value = outcome["answer"]
    if len(value) > 12 or len(wire(value).encode()) > 1000:
        raise ValueError("Calculated result exceeds the bounded answer limit")
    if any(not str(x).strip() for x in value):
        raise ValueError("Requested result contains an empty value")
    signature = hashlib.sha256(wire([t.id, t.revision, outcome["receiptSHA256"]]).encode()).hexdigest()
    return value, proof, signature


def compact(t, p, value, proof, sig):
    out = dict(
        value=value,
        expression=describe(t, p),
        source=dict(file=t.file, table=t.place, revision=t.revision),
        rows=dict(checked=len(proof["inspectedRows"]), matched=len(proof["matchingRows"]), total=len(t.rows)),
        receipt=encode_ref(t, p, sig),
    )
    if p["op"] == "difference":
        out["rows"]["rightMatched"] = len(proof["rightMatchingRows"])
    if p["op"] in {"sum", "avg", "min", "max", "difference"}:
        used = set(proof["matchingRows"]) | set(proof["rightMatchingRows"])
        symbols = {v[1] for n in used if (v := core.number(t.rows[n - 2][p["column"]])) is not None}
        if len(symbols) == 1 and (unit := symbols.pop()):
            out["unit"] = unit
    return out


def proof_events(table, plan, proof):
    cols = {f["column"] for f in plan.get("filters", []) + plan.get("rightFilters", [])}
    cols.update(plan[k] for k in ("column", "orderBy") if k in plan)
    if not cols:
        cols.add(0)
    for c in sorted(cols):
        yield dict(kind="header", column=c, address=table.coordinates[0][c], value=table.head[c])
    matched = set(proof["matchingRows"])
    right = set(proof["rightMatchingRows"])
    cells = iter(proof["inputCells"])
    pending = next(cells, None)
    for native_row in proof["inspectedRows"]:
        row = native_row - 1
        event = dict(kind="row", dataOrdinal=row, firstCell=table.coordinates[row][0], matched=native_row in matched)
        if plan["op"] == "difference":
            event["rightMatched"] = native_row in right
        yield event
        prefix = f"R{native_row}C"
        while pending is not None and pending[0].startswith(prefix):
            col = int(pending[0][len(prefix) :]) - 1
            assert table.rows[row - 1][col] == pending[1]
            yield dict(kind="operand", column=col, address=table.coordinates[row][col], value=pending[1])
            pending = next(cells, None)
    assert pending is None


def page(events, offset, limit):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 32:
        raise ValueError("Use a nonnegative event offset and a limit from 1 through 32")
    if not 0 <= offset < len(events):
        raise ValueError("Receipt page offset is outside the evidence")
    out = []
    size = 0
    for e in events[offset : offset + limit]:
        cost = len(wire(e).encode()) + 1
        if size + cost > 4096:
            break
        out.append(e)
        size += cost
    assert out
    end = offset + len(out)
    return dict(events=out, nextOffset=end if end < len(events) else None, totalEvents=len(events))
