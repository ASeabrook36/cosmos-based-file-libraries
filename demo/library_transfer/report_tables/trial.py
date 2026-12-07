"""Search public report pages for rows and prose with and without verified header relationships."""

import argparse
import gzip
import hashlib
import json
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid

REV = "0f16e2867befa6840783e58be38c9efb9229d742"
ARMS = ("flat", "nearby", "raw425_neighbor", "raw_multiscale", "rankOnly", "previousLine", "headers")


def norm(s):
    return " ".join(s.split())


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def inventory(data, part):
    splits = {}
    for name in ("dev", "test"):
        reports = defaultdict(list)
        for r in study.read(data / ("finqa-" + name + ".json")):
            reports[r["filename"].rsplit("/", 1)[0]].append(r)
        splits[name] = reports
    for report, items in sorted(splits[part].items()):
        shared = report in splits["dev"] and report in splits["test"]
        if shared and ("dev", "test")[int(sha(report)[:4], 16) % 2] != part:
            continue
        if len({r["filename"] for r in items}) >= 2:
            yield report, items


def project(items):
    pages = {}
    lookup = {}
    changed = {}
    for item in items:
        orig = item["filename"]
        page = "p-" + sha(orig)[:7] + ".md"
        source = []
        mapping = {}

        pre = item["pre_text"]
        keyed = [(f"text_{i}", t) for i, t in enumerate(pre)]
        keyed.extend((f"table_{i}", " | ".join(row)) for i, row in enumerate(item["table"]))
        keyed.extend((f"text_{i}", t) for i, t in enumerate(item["post_text"], len(pre)))
        for key, text in keyed:
            value = norm(text)
            if value:
                mapping[key] = len(source) + 1
                source.append(value)
        assert page not in pages or pages[page] == source, orig
        pages[page] = source
        lookup[orig] = (page, mapping)
        changed[orig] = len(item["table"]) != len(item["table_ori"])
    return pages, lookup, changed


def prepare(data, out, cache, part):
    out = out / part
    out.mkdir(parents=True, exist_ok=True)
    reports = list(inventory(data, part))
    study.write_once(
        out / "design.json",
        dict(
            revision=REV,
            inputs={k: study.filehash(data / f"finqa-{k}.json") for k in ("dev", "test")},
            code=study.filehash(Path(__file__)),
            protocol=study.filehash(Path(__file__).with_name("protocol.md")),
            reportHashes=[sha(r) for r, _ in reports],
            questions=sum(len(items) for _, items in reports),
            arms=ARMS,
            budgets=[160, 900],
        ),
    )
    with DenseEncoder(cache) as enc:
        for number, (report, items) in enumerate(reports):
            dest = out / (sha(report) + ".json.gz")
            if dest.exists():
                continue
            pages, lookup, _ = project(items)
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for page, lines in pages.items():
                    (root / page).write_text("\n".join(lines) + "\n")
                start = perf_counter()
                eng = Engine(root, enc)
                raw = RawReader(eng)
                try:
                    byline = defaultdict(list)
                    for i, atom in enumerate(eng.atoms):
                        byline[atom.doc, atom.line].append(i)
                    header = {}
                    for page, locs in lookup.values():
                        head = locs.get("table_0")
                        if head is not None:
                            header.update(
                                {(page, n): head for k, n in locs.items() if k.startswith("table_") and n != head}
                            )
                    keys = sorted(byline)
                    texts = []
                    for page, n in keys:
                        head = header.get((page, n))
                        body = pages[page][n - 1]
                        texts.append(pages[page][head - 1] + "\n" + body if head else body)
                    ix = Hybrid(texts, enc)
                    init = perf_counter() - start
                    try:
                        results = {}
                        for item in items:
                            q = item["qa"]["question"]
                            scores = ix.scores(q, enc.encode([q], cache=False)[0])
                            groups = defaultdict(list)
                            for i in np.argsort(-scores, kind="stable"):
                                page, n = keys[i]
                                body = byline[page, n]
                                h = header.get((page, n))
                                groups["rankOnly"].append(body)
                                groups["previousLine"].append(byline.get((page, n - 1), []) + body if h else body)
                                groups["headers"].append(byline[page, h] + body if h else body)
                            row = {}
                            for cap in (160, 900):
                                for arm in ARMS:
                                    if arm in groups:
                                        view = eng._pack(groups[arm], cap)
                                    elif arm.startswith("raw"):
                                        view = raw.packet(q, arm, cap)
                                    else:
                                        view = eng.packet(q, arm, cap)
                                    assert view["tokens"] <= cap
                                    coords = []
                                    for a in view["sources"]:
                                        doc = a["document"]
                                        n = a["start_line"]
                                        lo = a["start_char"]
                                        hi = a["end_char"]
                                        assert n == a["end_line"] and pages[doc][n - 1][lo:hi] == a["text"]
                                        coords.append([doc, n, lo, hi])
                                    row[f"{arm}/{cap}"] = dict(tokens=view["tokens"], ranges=coords)
                            assert item["id"] not in results
                            results[item["id"]] = row
                        value = dict(
                            report=sha(report),
                            pages={p: sha("\n".join(s) + "\n") for p, s in pages.items()},
                            indexSeconds=init,
                            rows=results,
                        )
                        tmpfile = dest.with_suffix(".pending")
                        tmpfile.write_bytes(gzip.compress(json.dumps(value, separators=(",", ":")).encode(), mtime=0))
                        tmpfile.rename(dest)
                    finally:
                        ix.db.close()
                finally:
                    raw.close()
                    eng.close()
            print(part, number + 1, len(reports), flush=True)


def complete_line(text, ranges):
    end = 0
    for a, b in sorted(ranges):
        if text[end:a].strip():
            return False
        end = max(end, b)
    return not text[end:].strip()


def evaluate(data, out, part):
    out = out / part
    design = study.read(out / "design.json")
    assert study.filehash(Path(__file__)) == design["code"]
    results = []
    for report, items in inventory(data, part):
        pages, look, changed = project(items)
        rec = json.loads(gzip.decompress((out / (sha(report) + ".json.gz")).read_bytes()))
        assert rec["pages"] == {p: sha("\n".join(s) + "\n") for p, s in pages.items()}
        for item in items:
            original = item["filename"]
            doc, m = look[original]
            labels = item["qa"]["gold_inds"]
            if not labels or not set(labels) <= m.keys():
                results.append(dict(id=item["id"], report=sha(report), excluded="Unmapped benchmark row or sentence"))
                continue
            table = any(k.startswith("table_") for k in labels)
            prose = any(k.startswith("text_") for k in labels)
            lines = {m[k] for k in labels}
            with_head = lines | ({m["table_0"]} if table and "table_0" in m else set())
            metrics = {}
            for arm, packet in rec["rows"][item["id"]].items():
                intervals = defaultdict(list)
                for page, n, lo, hi in packet["ranges"]:
                    if doc == page:
                        intervals[n].append((lo, hi))

                page_present = bool(intervals)
                covered = {n for n in with_head if complete_line(pages[doc][n - 1], intervals.get(n, ()))}
                metrics[arm] = dict(
                    page=page_present,
                    whole=lines <= covered,
                    withHeaders=with_head <= covered,
                    tokens=packet["tokens"],
                )
            results.append(
                dict(
                    id=item["id"],
                    report=sha(report),
                    kind="mixed" if table and prose else "table" if table else "prose",
                    differentOriginalRowCount=changed[original],
                    arms=metrics,
                )
            )
    assert len(results) == design["questions"]
    groups = {}
    complete = [z for z in results if "arms" in z]
    for kind in ("all", "prose", "table", "mixed", "originalRowCountMatches"):
        rows = [
            z
            for z in complete
            if kind == "all"
            or z["kind"] == kind
            or (kind == "originalRowCountMatches" and not z["differentOriginalRowCount"])
        ]
        if not rows:
            continue
        totals = {
            key: {m: mean(r["arms"][key][m] for r in rows) for m in ("page", "whole", "withHeaders", "tokens")}
            for key in rows[0]["arms"]
        }
        intervals = {}
        for cap in (160, 900):
            for arm in ARMS[:-1]:
                a = f"headers/{cap}"
                b = f"{arm}/{cap}"
                by = defaultdict(list)
                for r in rows:
                    by[r["report"]].append(int(r["arms"][a]["withHeaders"]) - int(r["arms"][b]["withHeaders"]))
                sums = np.array([sum(v) for v in by.values()])
                n = np.array([len(v) for v in by.values()])
                draw = np.random.default_rng(151737).integers(len(n), size=(5000, len(n)))
                intervals[b] = list(100 * np.quantile(sums[draw].sum(1) / n[draw].sum(1), [0.025, 0.975]))
        groups[kind] = dict(
            questions=len(rows),
            reports=len({r["report"] for r in rows}),
            metrics=totals,
            headersDifference95PP=intervals,
        )
    study.write_once(
        out / "outcomes.json",
        dict(
            reports=len(design["reportHashes"]),
            questions=len(results),
            scorable=len(complete),
            groups=groups,
            rows=results,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--part", choices=("test", "dev"), required=True)
    for k in ("data", "out", "cache"):
        cli.add_argument("--" + k, type=Path, required=True)
    a = cli.parse_args()
    prepare(a.data, a.out, a.cache, a.part)
    evaluate(a.data, a.out, a.part)
