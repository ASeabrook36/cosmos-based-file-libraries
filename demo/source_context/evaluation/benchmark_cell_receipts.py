"""Check every content-addressed result against Census Office XML, independently of the worksheet projector."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from fli_demo.worksheet_cell_receipts import CellReceiptServer

STUDY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDY / "public_census"))
from verify_cohort import Native, column, row  # noqa: E402


def digest(data):
    return hashlib.sha256(data).hexdigest()


def native_pair(book, address):
    span = next((x for x in book.merged if x.split(":")[0] == address), address)
    return [span, book.cells[address]]


def normalized_number(raw):
    if re.fullmatch(r"-?\d+", raw):
        return str(int(raw))
    try:
        return str(float(raw))
    except ValueError:
        return raw


def verify_cell(book, name, body, refs, address, doc, end, release, owner, colnames):
    n, col = row(address), column(address)
    assert col in colnames and col != "A"
    headers = [native_pair(book, x) for x in book.labels(address, end)]
    keys = [native_pair(book, x) for x in book.labels(f"A{n}", end)]
    orig = book.path
    native_name = orig.name
    expected = {
        "document": doc,
        "workbook": native_name,
        "worksheet": book.sheet_name,
        "workbookSHA256": owner["source"],
        "sourceSHA256": owner["snapshot"],
        "title": [native_pair(book, "A2")],
        "release": [native_pair(book, f"A{release}")],
        "headers": headers,
        "row": [f"A{n}", book.cells[f"A{n}"]],
        "rowHeaders": keys,
        "cell": [address, normalized_number(book.cells[address])],
    }
    assert expected == json.loads(json.dumps(body)), (name, expected, body)
    assert (
        "cell-" + digest(json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())[:16]
        == name
    )
    true_rows = {2, release, n, *[row(h[0]) for h in headers + keys]}
    got = set()
    for ref in refs:
        docref, a, b = re.fullmatch(r"(.+):L(\d+)-L(\d+)", ref).groups()
        assert docref == doc
        got.update(range(int(a), int(b) + 1))
    assert got == true_rows
    return book.cells[address]


def run(corpus):
    start = perf_counter()
    server = CellReceiptServer(corpus, max_calls=None)
    init = perf_counter() - start
    counts, per_book, observed, timings, searches = Counter(), {}, set(), [], {}
    books = sorted((corpus.parent / "originals").glob("*.xlsx"))
    for p in books:
        b = Native(p)
        doc = p.name + ".md"
        end = 5 if "-CHG" in b.sheet_name else 4
        # Census's authored legend and release are independent of projected metadata.
        release_rows = [row(k) for k, v in b.cells.items() if column(k) == "A" and v.startswith("Release Date:")]
        assert len(release_rows) == 1
        release = release_rows[0]
        data_rows = sorted({row(k) for k in b.cells if column(k) != "A" and row(k) > end})
        assert len(data_rows) == 57
        columns = {column(k) for k in b.cells if row(k) in data_rows}
        owner = {"source": digest(p.read_bytes()), "snapshot": digest((corpus / doc).read_bytes())}
        tally = Counter()
        for n in data_rows:
            label = b.cells[f"A{n}"]
            queue = {"row": label, "workbooks": [doc]}
            start = perf_counter()
            packet = server.call("read_worksheet_cells", queue)
            timings.append(perf_counter() - start)
            assert packet["nextOffset"] is None
            binding = server.bindings(packet)
            addresses = {k for k in b.cells if row(k) == n and column(k) != "A"}
            assert {item[0]["cell"][0] for item in binding.values()} == addresses
            if label not in searches:
                searches[label] = server.call("search_worksheet", {"query": label})
            search = searches[label]
            assert packet["cellCitations"][doc] == search["cellCitations"][doc]
            for k, (body, refs) in binding.items():
                assert k not in observed
                observed.add(k)
                val = verify_cell(b, k, body, refs, body["cell"][0], doc, end, release, owner, columns)
                tally["cells"] += 1
                tally["parentAnchors"] += len(body["headers"])
                tally["printedMarkers"] += int(val in ("(X)", "-"))
                tally["rowAndHeaderSourceRanges"] += len(refs)
            tally["dataRows"] += 1
        per_book[p.name] = {**dict(tally), **owner}
        counts.update(tally)
    return {
        "method": (
            "Independent XLSX XML cell strings, merged ranges, official printed title and release. "
            "Every datum tested through exact lookup and row search."
        ),
        "documents": len(books),
        "distinctHandles": len(observed),
        "searchQueries": len(searches),
        "counts": dict(counts),
        "workbooks": per_book,
        "coldInitSeconds": round(init, 6),
        "medianExactRowSeconds": round(median(timings), 6),
        "maxExactRowSeconds": round(max(timings), 6),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, default=STUDY / "libraries/census/corpus")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    result = run(a.corpus)
    raw = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if a.output:
        a.output.write_text(raw)
    print(raw)
