"""Freeze and score the same boundary experiment across scoped and unscoped sources."""

import argparse
import bisect
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from demo.library_transfer.analysis import visible
from demo.library_transfer.eval import study
from demo.library_transfer.legal_scope.evaluate import judge, merge
from demo.library_transfer.legal_scope.sources import source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.source_boundaries import reader


def corpora(data, panel, truth):
    if panel in ("privacy", "contract"):
        for name, lines, starts, qs, gold in source(data, panel, truth=truth):
            length = starts[-1] + len(lines[-1])
            chars = [" "] * length
            for i, (pos, line) in enumerate(zip(starts, lines, strict=True)):
                chars[pos : pos + len(line)] = line
                if i > 0 and pos > starts[i - 1] + len(lines[i - 1]):
                    chars[pos - 1] = "\n"
            yield name, {"document": "".join(chars)}, qs, gold
    else:
        design, _ = study.verify_seal(study.root_for(panel + "-base"))
        fixture = study.ROOT / design["fixture"]
        corpus = fixture / "corpus"
        docs = {p.relative_to(corpus).as_posix(): p.read_text() for p in sorted(corpus.rglob("*.md"))}
        neutral = study.read(study.root_for(panel + "-base") / "questions.json")
        qs = {r["id"]: r["question"] for r in neutral}
        gold = {r["id"]: r for r in study.read(fixture / "gold.json")} if truth else {}
        yield panel, docs, qs, gold


def source_proof(q, layouts, ranges):
    lines = {doc: content for doc, content, _ in layouts}
    shown = defaultdict(list)
    by_doc = defaultdict(list)
    for idx, a, b in ranges:
        by_doc[idx].append((a, b))
    for idx, spans in by_doc.items():
        doc, _, offsets = layouts[idx]
        for a, b in spans:
            first = bisect.bisect_right(offsets, a) - 1
            last = bisect.bisect_right(offsets, b - 1) - 1
            for i in range(first, last + 1):
                pos = offsets[i]
                lo = max(0, a - pos)
                hi = min(len(lines[doc][i]), b - pos)
                if hi > lo:
                    shown[doc, i + 1].append((lo, hi))
    facts = []
    for fact in q["facts"]:
        variants = [v for v in [fact["evidence"], *fact.get("alternatives", [])] if v]
        if not variants:
            return None
        facts.append(any(all(visible(shown, ref, lines) for ref in alt) for alt in variants))
    return int(all(facts)) if facts else None


def run(data, root, cache, panel):
    out = root / panel
    out.mkdir(parents=True, exist_ok=True)
    study.write_once(
        out / "design.json",
        dict(
            panel=panel,
            reader=study.filehash(Path(reader.__file__)),
            runner=study.filehash(Path(__file__)),
            plan=study.filehash(Path(__file__).with_name("protocol.md")),
            caps=[160, 450, 900],
            arms=list(reader.ARMS),
        ),
    )
    with DenseEncoder(cache) as enc:
        for name, docs, qs, _ in corpora(data, panel, False):
            dest = out / (study.qc.digest(name.encode())[:16] + ".json.gz")
            if dest.exists():
                continue
            engine = reader.Search(docs, enc)
            try:
                rows = {}
                for k, q in qs.items():
                    rows[k] = engine.query(q, enc.encode([q])[0])
                geom = []
                for b in engine.bodies:
                    n = {i for _, i in b.natural[:-1]}
                    s = {i for _, i in b.artificial()[:-1]}
                    geom.append(dict(words=len(b.words), boundaries=len(n), unchanged=len(n & s)))
                dataout = dict(
                    hashes={k: study.qc.digest(s.encode()) for k, s in docs.items()},
                    geometry=geom,
                    indexSeconds=engine.seconds,
                    vectors={k: len(v.vectors) for k, v in engine.indices.items()},
                    rows=rows,
                )
                temp = dest.with_suffix(".pending")
                temp.write_bytes(gzip.compress(json.dumps(dataout, separators=(",", ":")).encode(), mtime=0))
                temp.rename(dest)
            finally:
                engine.close()
            print(panel, len(list(out.glob("*.gz"))), "saved", flush=True)
    events = []
    geometry = defaultdict(int)
    for name, docs, qs, gold in corpora(data, panel, True):
        dest = out / (study.qc.digest(name.encode())[:16] + ".json.gz")
        packed = json.loads(gzip.decompress(dest.read_bytes()))
        assert packed["hashes"] == {k: study.qc.digest(s.encode()) for k, s in docs.items()}
        for b in packed["geometry"]:
            for k, v in b.items():
                geometry[k] += v
        layouts = []
        for doc, text in docs.items():
            starts = []
            pos = 0
            for line in text.splitlines(keepends=True):
                starts.append(pos)
                pos += len(line)
            layouts.append((doc, text.splitlines(), starts))
        original_docs = {}
        if panel in ("u1", "u2"):
            fixture = study.RECORDS / "unscoped" / panel.upper()
            original_docs = {
                r["id"]: r["sourceDocument"] for r in study.read(fixture / "candidates.json") if "sourceDocument" in r
            }
        for k in qs:
            metrics = {}
            for arm, p in packed["rows"][k].items():
                if panel in ("privacy", "contract"):
                    text = docs["document"]
                    stats = judge(merge([(a, b) for d, a, b in p["ranges"]], text), gold[k]["primary"], text)
                    score = stats["recall"] if stats else None
                else:
                    score = source_proof(gold[k], layouts, p["ranges"])
                metrics[arm] = dict(score=score, tokens=p["tokens"])
            events.append(
                dict(question=k, group=name if panel in ("privacy", "contract") else original_docs[k], arms=metrics)
            )
    groups = {}
    for cap in (160, 450, 900):
        results = {}
        for arm in reader.ARMS:
            key = f"{arm}/{cap}"
            values = [r["arms"][key]["score"] for r in events if r["arms"][key]["score"] is not None]
            results[arm] = dict(
                n=len(values), score=mean(values), tokens=mean(r["arms"][key]["tokens"] for r in events)
            )
        for arm in ("natural", "withHeader"):
            intervals = {}
            for control in ("shifted", "raw85", "flat", "nearby", "wideNearby"):
                by = defaultdict(list)
                for row in events:
                    a = row["arms"][f"{arm}/{cap}"]["score"]
                    b = row["arms"][f"{control}/{cap}"]["score"]
                    if a is not None:
                        by[row["group"]].append(a - b)
                sums = np.array([sum(v) for v in by.values()])
                sizes = np.array([len(v) for v in by.values()])
                samples = np.random.default_rng(9282).integers(len(by), size=(5000, len(by)))
                intervals[control] = list(
                    100 * np.quantile(sums[samples].sum(1) / sizes[samples].sum(1), [0.025, 0.975])
                )
            results[arm]["paired95PP"] = intervals
        groups[str(cap)] = results
    study.write_once(
        out / "outcomes.json", dict(geometry=dict(geometry), questions=len(events), summary=groups, rows=events)
    )
    print(panel, "complete", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--panel", choices=("privacy", "contract", "u1", "u2"), required=True)
    for k in ("data", "out", "cache"):
        cli.add_argument("--" + k, type=Path, required=True)
    a = cli.parse_args()
    run(a.data, a.out, a.cache, a.panel)
