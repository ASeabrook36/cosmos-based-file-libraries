"""Run the repository CSV extractor and 425/500-token chunkers on two frozen, human-authored financial table panels."""

import asyncio
import csv
import hashlib
import io
import json
import re
import sys
import tempfile
from collections import Counter, defaultdict
from functools import partial
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import numpy as np

from demo.library_transfer.current_baseline import engine as current
from demo.library_transfer.eval import study
from demo.library_transfer.public_panel.prepare import order
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from fli.chunking import Chunker, TiktokenTokenizer
from fli.extraction import extract

sys.path.insert(0, str(study.HERE))
import numeric_table_opportunity as original  # noqa: E402
from typed_table_reader import Table  # noqa: E402

OUT = study.root_for("library-csv-finance")
CAPS = (160, 300, 900)
ARMS = (
    "v425",
    "v425_neighbors",
    "v500",
    "v500_neighbors",
    "labeled_rows",
    "labeled_headers",
    "labeled_same_order",
    "original_grid_rows",
)
STAGES = ("typed-table-subtraction", "typed-table-percent")


def cells(source):
    """Map exact printed column labels and values in CSV extraction to the original input cell coordinates."""
    main = next(i for i, row in enumerate(source) if any(c.strip() for c in row))
    headers = [h.strip() for h in source[main]]
    annotated = {}
    for rid, row in enumerate(source):
        if rid <= main or not any(c.strip() for c in row):
            continue
        line = f"Row {rid + 1}. "
        spans = []
        for c, raw in enumerate(row):
            val = raw.strip()
            if not val:
                continue
            if spans:
                line += "; "
            h = headers[c] if c < len(headers) else ""
            if h:
                spans.append((len(line), len(line) + len(h), (main, c)))
            line += (h or f"column {c + 1}") + ": "
            spans.append((len(line), len(line) + len(val), (rid, c)))
            line += val
        for a, b, (r, c) in spans:
            assert line[a:b] == source[r][c].strip()
        annotated[rid] = (line, spans)
    return annotated, main


def row_view(doc, ranked, cap, annotated):
    text = f"[{doc}]"
    mask = set()
    for r in dict.fromkeys(ranked):
        if r not in annotated:
            continue
        line, loc = annotated[r]
        updated = text + "\n" + line
        if tokens(updated) <= cap:
            text = updated
            mask.update(k for _, _, k in loc)
    return text, mask


def native_mask(packet, locations):
    intervals = defaultdict(list)
    for s in packet["sources"]:
        n = s["start_line"]
        assert n == s["end_line"]
        base, spans = locations[n]
        assert base[s["start_char"] : s["end_char"]] == s["text"]
        for left, right, k in spans:
            a, b = max(left, s["start_char"]), min(right, s["end_char"])
            if a < b:
                intervals[k, n, left, right].append((a, b))
    seen = set()
    for (k, _, lo, hi), xs in intervals.items():
        stop = lo
        for a, b in sorted(xs):
            if a <= stop:
                stop = max(stop, b)
        if stop >= hi:
            seen.add(k)
    return seen


def render_table(base, doc, raw, encoder, questions):
    buf = io.StringIO(newline="")
    csv.writer(buf).writerows(raw)
    blob = buf.getvalue().encode("utf-8")
    target = OUT / "corpus" / doc
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(blob)
    assert target.read_bytes() == blob and list(csv.reader(io.StringIO(blob.decode(), newline=""))) == raw
    pub = asyncio.run(extract(blob, filename=doc, content_type="text/csv", ocr=None))
    assert pub.outcome == "ok" and not pub.ocr_applied and pub.sections
    annotated, first = cells(raw)
    lines = []
    locations = {}
    returned = []
    for section in pub.sections:
        assert section.location["sheet"] == section.heading
        lines.append("# " + section.heading)
        locations[len(lines)] = (lines[-1], [])
        for line in section.text.splitlines():
            match = re.match(r"Row (\d+)\. ", line)
            assert match
            r = int(match[1]) - 1
            assert annotated[r][0] == line
            assert section.location["rowStart"] <= r + 1 <= section.location["rowEnd"]
            returned.append(r)
            lines.append(line)
            locations[len(lines)] = annotated[r]
    assert returned == list(annotated)
    projection = base / (doc + ".md")
    projection.write_text("\n".join(lines) + "\n")
    direct = {}
    for size in (425, 500):
        chunker = Chunker(TiktokenTokenizer(), target=size, overlap=50)
        actual = chunker.chunk(pub.sections)
        with patch.object(current, "Chunker", partial(Chunker, target=size, overlap=50)):
            title, chunks, _, _ = current.locate_chunks(projection, base)
        assert [(c.text, c.heading) for c in actual] == [(c.text, c.heading) for c in chunks]
        for c in chunks:
            c.document = doc
            c.revision = hashlib.sha256(blob).hexdigest()
            for p in c.pieces:
                source, _ = locations[p.line]
                assert c.text[p.start : p.end] == source[p.column : p.column + p.end - p.start]
        direct[size] = current.NativeIndex(chunks, {doc: title}, encoder)
    ids = list(annotated)
    ranked = Hybrid([annotated[r][0] for r in ids], encoder)
    grid = Table(raw, doc, encoder)
    outputs = []
    try:
        for question in questions:
            query = question["question"]
            vector = encoder.encode([query], cache=False)[0]
            labeled_order = [ids[i] for i in np.argsort(-ranked.scores(query, vector), kind="stable")]
            typed_order = grid.rank(query)
            headers = [r for r in ids if r < grid.nhead]
            for cap in CAPS:
                views = {}
                for size in (425, 500):
                    for neighbor in [False, True]:
                        view = direct[size].packet(query, vector, neighbor=neighbor, budget=cap)
                        key = f"v{size}" + ("_neighbors" if neighbor else "")
                        views[key] = (view["text"], native_mask(view, locations))
                for key, order_rows in [
                    ("labeled_rows", labeled_order),
                    ("labeled_headers", headers + labeled_order),
                    ("labeled_same_order", headers + typed_order),
                ]:
                    views[key] = row_view(doc, order_rows, cap, annotated)
                shown, rendered = grid.packet(query, typed_order, cap, "ranked_rows")
                views["original_grid_rows"] = (rendered, shown)
                assert tuple(views) == ARMS
                for arm, (text, mask) in views.items():
                    assert tokens(text) <= cap
                    outputs.append(
                        dict(
                            id=question["id"],
                            genre=question["genre"],
                            document=doc,
                            cap=cap,
                            arm=arm,
                            tokens=tokens(text),
                            text=text,
                            visibleSourceCells=[list(k) for k in sorted(mask)],
                        )
                    )
    finally:
        for v in direct.values():
            v.hybrid.db.close()
        ranked.db.close()
        grid.close()
    meta = dict(
        sha256=hashlib.sha256(blob).hexdigest(),
        extraction=pub.extraction_version,
        firstNonemptyRow=first + 1,
        governingRows=grid.nhead,
        sections=len(pub.sections),
        nativeRows=len(annotated),
        columns=max(map(len, raw)),
        nonblankCells=sum(bool(c.strip()) for r in raw for c in r),
        originalHeaderOccurrences=sum(k[0] == first for _, loc in annotated.values() for _, _, k in loc),
        originalValueOccurrences=sum(k[0] != first for _, loc in annotated.values() for _, _, k in loc),
        chunks={str(k): len(v.chunks) for k, v in direct.items()},
        extractedTextSHA256=study.qc.digest(pub.text.encode()),
        originalBodyPreserved=True,
    )
    return outputs, meta


def views(source):
    assert study.filehash(source) == original.SOURCE_SHA
    data = {d["table"]["uid"]: d for d in json.loads(source.read_bytes())}
    receipt = {
        "upstreamSHA256": original.SOURCE_SHA,
        "caps": list(CAPS),
        "arms": list(ARMS),
        "input": "Table-only CSV export of the published original strings. The source report prose is separate.",
        "baseline": "Native extraction of CSV bytes. Audited spans for every authored repeated label and "
        "cell, actual Chunker targets 425 and repository default 500 with 50-token overlap. Local fixed hybrid ranker "
        "and identical scope. The previously tested leading clip puts a bounded visible prefix of an oversized chunk "
        "under each source budget. Neighbors take the better of the two adjacent physical chunks.",
        "rowControls": "Rank extracted labeled lines. Other controls prepend remaining inferred header rows "
        "or reuse the original-grid rank order with the same inference, while rendering extracted labeled lines.",
        "scoring": "Coordinates in the original CSV grid. Generated column N is never a source header. Count only "
        "substantive column labels and values that fully appeared. Compare the two original operands and their labels.",
        "sourceModules": {
            k: study.filehash(study.ROOT / k)
            for k in [
                "src/fli/extraction.py",
                "src/fli/chunking.py",
                "demo/library_transfer/current_baseline/engine.py",
                "demo/library_transfer/eval/typed_table_reader.py",
            ]
        },
    }
    study.write_once(OUT / "protocol.json", receipt)
    groups = defaultdict(list)
    for stage in STAGES:
        folder = study.root_for(stage)
        assert study.filehash(folder / "view-answers.json") == study.read(folder / "view-lock.json")["viewsSHA256"]
        source_ids = {v["id"]: v["document"] for v in study.read(folder / "view-answers.json")}
        for q in study.read(folder / "questions.json"):
            groups[source_ids[q["id"]]].append(dict(id=q["id"], question=q["question"], genre=stage))
    result = []
    manifest = {}
    with (
        tempfile.TemporaryDirectory(prefix="library-native-csv-") as d,
        DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc,
    ):
        for uid, questions in sorted(groups.items()):
            doc = "finance-" + order("finance", uid)[:10] + ".csv"
            rows, meta = render_table(Path(d), doc, data[uid]["table"]["table"], enc, questions)
            result.extend(rows)
            manifest[doc] = {**meta, "upstream": uid}
    assert len(manifest) == 105 and len(result) == 134 * len(CAPS) * len(ARMS)
    study.write_once(OUT / "sources.json", manifest)
    study.write_once(OUT / "views.json", result)
    study.write_once(
        OUT / "freeze.json",
        dict(
            protocolSHA256=study.filehash(OUT / "protocol.json"),
            sourcesSHA256=study.filehash(OUT / "sources.json"),
            viewsSHA256=study.filehash(OUT / "views.json"),
        ),
    )
    print("Frozen", len(manifest), "CSV sources", len(result), "views.", flush=True)


def score(source):
    from demo.library_transfer.analysis import paired

    receipts = study.read(OUT / "freeze.json")
    assert (
        study.filehash(OUT / "views.json") == receipts["viewsSHA256"] and study.filehash(source) == original.SOURCE_SHA
    )
    data = {d["table"]["uid"]: d for d in json.loads(source.read_bytes())}
    source_ids = study.read(OUT / "sources.json")
    coordinates = {}
    for p in [
        study.root_for("numeric-table-opportunity") / "source-opportunity.json",
        study.root_for("typed-table-percent") / "coordinate-oracle.json",
    ]:
        coordinates.update({v["id"]: v for v in study.read(p)["questions"]})
    by = defaultdict(list)
    matched = defaultdict(lambda: defaultdict(dict))
    docs = {}
    for v in study.read(OUT / "views.json"):
        uid = source_ids[v["document"]]["upstream"]
        grid = original.source_grid(data[uid]["table"]["table"])[0]
        gold = coordinates[v["id"]]
        assert gold["document"] == uid
        operands = {tuple(k) for k in gold["zeroBasedSourceCells"]}
        cols = {c for _, c in operands} | {0}
        proof = operands | {(r, 0) for r, _ in operands}
        for r in range(original.heading_count(grid)):
            valued = [c for c, x in enumerate(grid[r]) if x]
            proof.update((r, c) for c in valued if c in cols or len(valued) == 1)
        shown = {tuple(k) for k in v["visibleSourceCells"]}
        metrics = dict(
            operands=operands <= shown,
            withLabels=proof <= shown,
            tokens=v["tokens"],
            document=v["document"],
            id=v["id"],
            genre=v["genre"],
            cap=v["cap"],
            arm=v["arm"],
        )
        by[v["cap"], v["arm"]].append(metrics)
        matched[v["cap"]]["all", v["id"]][v["arm"]] = dict(supported=metrics["withLabels"], genre=v["genre"])
        docs[v["id"]] = v["document"]
    summary = []
    for (cap, arm), rows in sorted(by.items()):
        summary.append(
            dict(
                cap=cap,
                arm=arm,
                n=len(rows),
                operands=sum(x["operands"] for x in rows),
                withLabels=sum(x["withLabels"] for x in rows),
                meanTokens=mean(x["tokens"] for x in rows),
                byFamily={
                    s: dict(
                        Counter(
                            withLabels=sum(x["withLabels"] for x in rows if x["genre"] == s),
                            n=sum(x["genre"] == s for x in rows),
                        )
                    )
                    for s in STAGES
                },
            )
        )
    contrasts = {
        str(cap): {arm: paired(matched[cap], arm, "original_grid_rows", docs) for arm in ARMS[:-1]} for cap in CAPS
    }
    study.write_once(
        OUT / "results.json",
        dict(
            freezeSHA256=study.filehash(OUT / "freeze.json"),
            summaries=summary,
            contrasts=contrasts,
            rows=[x for rows in by.values() for x in rows],
        ),
    )
    print([(s["cap"], s["arm"], s["withLabels"], round(s["meanTokens"])) for s in summary])


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["views", "score"])
    p.add_argument("--source", type=Path, default=Path("/private/tmp/library-public-bench/tatqa.json"))
    a = p.parse_args()
    (views if a.action == "views" else score)(a.source)
