"""Source-size census for every table in the upstream unseen split, without evaluating any answer."""

import csv
import io
import json
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from statistics import median

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import planning, prepare
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import select
from demo.library_transfer.verified_table_ops.operation import Table

from .run import OUT


def run():
    # Only the context key is consumed from the publisher's question manifest.
    with zipfile.ZipFile(select.ZIP) as z, tempfile.TemporaryDirectory(prefix="wtq-source-census-") as tmp:
        names = Counter(
            row["context"]
            for row in csv.DictReader(
                io.StringIO(z.read(select.PREFIX + "data/pristine-unseen-tables.tsv").decode()), delimiter="\t"
            )
        )
        lengths = []
        for context, count in sorted(names.items()):
            p = Path(tmp) / "table.tsv"
            p.write_bytes(z.read(select.PREFIX + context.removesuffix("csv") + "tsv"))
            t = Table.read(p)
            meta = json.loads(z.read(select.PREFIX + context.replace("csv", "page").replace(".page", ".json")))
            pref = planning.preview(t, meta["title"])["text"]
            doc = prepare.order("source", context)[:16]
            card = f"[{doc}:L1-L{len(t.literal.splitlines())}]\n" + t.literal
            lengths.append(dict(size=tokens(pref + "\n\n" + card), questions=count, rows=len(t.rows)))
    if not lengths:
        raise ValueError("Missing original source tables")
    qn = sum(x["questions"] for x in lengths)
    weights = [v["size"] for v in lengths for _ in range(v["questions"])]
    report = dict(
        upstream=select.COMMIT,
        method=(
            "Original TSV and the ordinary native preview, one source-ordered citation. "
            "Uses no reference answers or retrieval outcomes."
        ),
        tables=len(lengths),
        questions=qn,
        medianByTable=median(v["size"] for v in lengths),
        medianByQuestion=median(weights),
        maximum=max(v["size"] for v in lengths),
        fits={
            str(cap): dict(
                tables=sum(v["size"] <= cap for v in lengths),
                questions=sum(v["questions"] for v in lengths if v["size"] <= cap),
            )
            for cap in (160, 900, 5000)
        },
    )
    study.write_once(OUT / "upstream-size-census.json", report)
    print(report, flush=True)


if __name__ == "__main__":
    run()
