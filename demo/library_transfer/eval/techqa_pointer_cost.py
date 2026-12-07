"""Use verified authored field addresses without a second semantic index or a second query embedding."""

import gzip
import json
import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study, techqa_sections, techqa_source
from demo.library_transfer.eval import techqa_field_pairs as fields
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

OUT = fields.OUT / "pointer-cost"
ARMS = ("raw125", "pairStart", "pairExistingWindow", "roleStart", "roleExistingWindow")


def nonblank(text):
    return len(re.sub(r"\s+", "", text))


class Addresses:
    def __init__(self, physical, meta, encoder):
        self.docs = {k: reader.Source(k, s) for k, s in physical.items()}
        self.encoder = encoder
        self.raw = {}
        self.index = {}
        for width in (125, 500):
            spans = [r for obj in self.docs.values() for r in obj.windows(obj.root, width)]
            terms = [
                s.doc + "\n" + " ".join(meta[s.doc]["title"].split()) + "\n" + physical[s.doc][s.lo : s.hi]
                for s in spans
            ]
            self.raw[width] = spans
            self.index[width] = Hybrid(terms, encoder)
        self.by_file = {}
        self.address_json = {}
        tic = perf_counter()
        two_level_window_count = 0
        for name, source in self.docs.items():
            parts, connections = fields.parse(name, source.text, meta[name])
            triggers = [s for s in parts if s.role in fields.TRIGGER]
            answers = [s for s in parts if s.role in fields.DESTINATION and source.text[s.body : s.end].strip()]
            self.by_file[name] = triggers, connections, answers
            two_level_window_count += sum(
                len(source.windows(reader.Span(name, s.start, s.end), 125))
                for s in parts
                if source.text[s.body : s.end].strip()
            )
            parts_to_store = [s for s in parts if s in triggers or s in answers]
            self.address_json[name] = {
                "sourceSHA256": study.qc.digest(source.text.encode()),
                "fields": [[s.start, s.body, s.end, s.label, s.xpath] for s in parts_to_store],
                "destinations": [[s.start, t.start] for s, t in connections.items()],
            }
        self.address_parse_ms = 1000 * (perf_counter() - tic)
        self.field_vector_count_avoided = two_level_window_count

    def close(self):
        for ix in self.index.values():
            ix.db.close()

    def packet(self, question, arm):
        start = perf_counter()
        vector = self.encoder.encode([question], cache=False)[0]
        ranks = {width: np.argsort(-self.index[width].scores(question, vector), kind="stable") for width in (125, 500)}
        fine = defaultdict(list)
        for i in ranks[500]:
            s = self.raw[500][i]
            fine[s.doc].append(s)
        order = [self.raw[125][i] for i in ranks[125]]
        hit = order[0]
        src = self.docs[hit.doc]
        target = None
        if arm != "raw125":
            triggers, connections, answers = self.by_file[hit.doc]
            if arm.startswith("pair"):
                active = {
                    connections.get(s)
                    for s in triggers
                    if nonblank(src.text[max(hit.lo, s.body) : min(hit.hi, s.end)]) >= 12
                }
                target = next(iter(active)) if len(active) == 1 else None
            elif len(answers) == 1:
                target = answers[0]
        if target:
            window = None
            if arm.endswith("ExistingWindow"):
                for s in order:
                    if s.doc != hit.doc:
                        continue
                    a, b = max(s.lo, target.body), min(s.hi, target.end)
                    if nonblank(src.text[a:b]) >= 12:
                        window = reader.Span(hit.doc, max(s.lo, target.start), b)
                        break
            if window is None:
                window = src.windows(reader.Span(hit.doc, target.body, target.end), 125)[0]
            order.insert(1, window)
        proxy = reader.Library.__new__(reader.Library)
        proxy.docs, proxy.units = self.docs, {"custom": order}
        view = proxy.packet("custom", 300, {"custom": range(len(order))}, {}, fine, {"custom": 0.0, "fixed500": 0.0})
        elapsed = 1000 * (perf_counter() - start)
        text = "\n\n".join(self.docs[k].card(reader.Span(k, a, b)) for k, a, b in view["ranges"])
        assert tokens(text) == view["tokens"] <= 300
        return dict(
            firstHit=[hit.doc, hit.lo, hit.hi],
            field=target.locator if target else None,
            ranges=view["ranges"],
            tokens=view["tokens"],
            textSHA256=study.qc.digest(text.encode()),
        ), elapsed


def freeze():
    OUT.mkdir(parents=True, exist_ok=True)
    files = [Path(__file__), Path(fields.__file__), Path(reader.__file__), fields.OUT / "pointer-cost-protocol.md"]
    study.write_once(OUT / "freeze.json", {str(p.relative_to(study.ROOT)): study.filehash(p) for p in files})


def open_panel(panel):
    path = OUT / f"{panel}.json"
    if path.exists():
        return
    original = techqa_source.OUT / panel
    meta = study.read(original / "files.json")
    physical = {k: (original / "corpus" / k).read_bytes().decode() for k in meta}
    questions = {r["id"]: r["question"] for r in study.read(original / "questions.json")}
    measured = defaultdict(list)
    views = {}
    orders = list((i, a) for i in questions for a in ARMS)
    diagnostic = {}
    with DenseEncoder("/private/tmp/library-techqa-title.sqlite") as encoder:
        index = Addresses(physical, meta, encoder)
        try:
            packed = json.dumps(index.address_json, separators=(",", ":"), ensure_ascii=False).encode()
            diagnostic.update(
                rawPassageUnits={n: len(v) for n, v in index.raw.items()},
                rawSegmentVectorBytes={n: v.vectors.nbytes for n, v in index.index.items()},
                rawSegmentFTSBytes={n: len(v.db.serialize()) for n, v in index.index.items()},
                sourcePointerJSONBytes=len(packed),
                sourcePointerJSONGzipBytes=len(gzip.compress(packed, mtime=0)),
                pointerBuildMS=index.address_parse_ms,
                fieldIndexVectorsAvoided=index.field_vector_count_avoided,
                fieldIndexVectorBytesAvoided=index.field_vector_count_avoided
                * index.index[125].vectors.shape[1]
                * index.index[125].vectors.itemsize,
            )
            study.write_once(OUT / f"{panel}-addresses.json", index.address_json)
            for replicate in range(3):
                random.Random(f"pointer-runtime/{panel}/{replicate}").shuffle(orders)
                for i, arm in orders:
                    answer, elapsed = index.packet(questions[i], arm)
                    if (i, arm) in views:
                        assert views[i, arm] == answer
                    else:
                        views[i, arm] = answer
                    measured[i, arm].append(elapsed)
        finally:
            index.close()
    study.write_once(
        path,
        dict(
            code=study.filehash(OUT / "freeze.json"),
            addresses=study.filehash(OUT / f"{panel}-addresses.json"),
            costs=diagnostic,
            cases=[dict(id=i, arm=a, queryMs=measured[i, a], **v) for (i, a), v in views.items()],
        ),
    )
    print("Pointer-only packets", panel, len(views), flush=True)


def score():
    locks = {p: study.filehash(OUT / f"{p}.json") for p in "AB"}
    rows = []
    for p in "AB":
        official = {r["id"]: r for r in study.read(techqa_source.OUT / p / "proof.json")}
        frozen = {s["id"]: s for s in json.loads(gzip.decompress((fields.OUT / p / "openings.json.gz").read_bytes()))}
        docs = {
            k: reader.Source(k, (techqa_source.OUT / p / "corpus" / k).read_bytes().decode())
            for k in study.read(techqa_source.OUT / p / "files.json")
        }
        for r in study.read(OUT / f"{p}.json")["cases"]:
            key = official[r["id"]]
            old = frozen[r["id"]]
            assert r["firstHit"] == old["firstHit"]
            if r["arm"].startswith("pair"):
                assert r["field"] == old["linkedTarget"]
            if r["arm"] == "raw125" or not r["field"]:
                assert all(r[k] == old["arms"]["raw125"][k] for k in ("ranges", "tokens", "textSHA256"))
            contents = "\n\n".join(docs[k].card(reader.Span(k, a, b)) for k, a, b in r["ranges"])
            assert tokens(contents) == r["tokens"] <= 300 and study.qc.digest(contents.encode()) == r["textSHA256"]
            exposed = [(a, b) for k, a, b in r["ranges"] if k == key["document"]]
            complete, coverage = techqa_sections.assess(key["witness"], exposed)
            rows.append(
                dict(
                    panel=p,
                    id=r["id"],
                    arm=r["arm"],
                    active=bool(r["field"]),
                    complete=complete,
                    coverage=coverage,
                    tokens=r["tokens"],
                    queryMs=r["queryMs"],
                )
            )
    counts = []
    for p in ("A", "B", "all"):
        for a in ARMS:
            subset = [r for r in rows if (p == "all" or r["panel"] == p) and r["arm"] == a]
            times = [t for r in subset for t in r["queryMs"]]
            counts.append(
                dict(
                    panel=p,
                    arm=a,
                    n=len(subset),
                    active=sum(r["active"] for r in subset),
                    complete=sum(r["complete"] for r in subset),
                    meanTokens=mean(r["tokens"] for r in subset),
                    nQueryTimes=len(times),
                    p50p95ms=np.quantile(times, [0.5, 0.95]).tolist(),
                )
            )
    study.write_once(OUT / "outcomes.json", dict(openingSHA256=locks, summary=counts, rows=rows))
    print([r for r in counts if r["panel"] == "all"], flush=True)


if __name__ == "__main__":
    import sys

    freeze()
    if "run" in sys.argv:
        for p in "AB":
            open_panel(p)
        score()
