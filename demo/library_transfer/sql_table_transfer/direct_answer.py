"""Present a bounded, audited original-table scalar directly when the caller requested a scalar."""

from decimal import Decimal, InvalidOperation

from demo.library_transfer.native_table_ops import service
from demo.library_transfer.verified_table_ops import operation

AGGREGATES = frozenset({"countRows", "countDistinct", "sum", "avg", "min", "max"})


def answer(table, expression, source_revision):
    if not expression or expression.get("op") not in AGGREGATES:
        return None
    result = operation.execute(table, expression)
    values = result.get("answer")
    if not result["certificate"] or not values or len(values) != 1:
        return None
    try:
        if not Decimal(values[0]).is_finite():
            return None
    except InvalidOperation:
        return None
    # The client keeps the immutable full receipt behind this short text.
    text = service.short(table, expression, result, 160)
    return dict(
        value=values[0],
        text=text,
        citation="[C]",
        sourceRevision=source_revision,
        sourceTableSHA=table.sha,
        receiptSHA=result["receiptSHA256"],
        receipt=result["receipt"],
    )


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    from . import prepare

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path)
    cli.add_argument("table")
    cli.add_argument("expression", type=json.loads)
    args = cli.parse_args()
    from contextlib import closing

    with closing(prepare.connect(args.database)) as db:
        columns = [r[1] for r in db.execute(f"PRAGMA table_info({prepare.quote(args.table)})")]
    assert columns, "Unknown table"
    revision = prepare.study.filehash(args.database)
    table, _ = prepare.source(args.database, args.table, columns)
    result = answer(table, args.expression, revision)
    if result:
        result = {k: v for k, v in result.items() if k != "receipt"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
