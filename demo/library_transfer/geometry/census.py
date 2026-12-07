"""Measure all specified source panels without reading packets, reader answers or outcomes."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.unscoped_public.prepare import read, save, sha

from .core import Geometry, Span

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
BASE = HERE.parents[2] / "records/library-transfer-20261206"
OUT = BASE / "evidence-geometry"
SOURCE = DEMO / "fixture"


class Documents:
    def __init__(self, corpus):
        self.corpus = corpus
        self.texts = {}
        self.lines = {}

    def span(self, e):
        doc = e["document"]
        if doc not in self.texts:
            text = (self.corpus / doc).read_text()
            lines = text.splitlines(keepends=True)
            offsets = []
            p = 0
            for line in lines:
                offsets.append(p)
                p += len(line)
            self.lines[doc] = (lines, offsets)
            self.texts[doc] = text
        lines, offsets = self.lines[doc]
        lo, hi = e["start_line"] - 1, e["end_line"] - 1
        a = offsets[lo] + e.get("start_char", 0)
        b = offsets[hi] + e.get("end_char", len(lines[hi].rstrip("\r\n")))
        assert 0 <= lo <= hi < len(lines) and 0 <= a < b <= len(self.texts[doc])
        if e.get("quote"):
            region = self.texts[doc][a:b]
            quote = e["quote"]
            if region != quote:
                k = region.find(quote)
                assert k >= 0 and "start_char" not in e and "end_char" not in e, (doc, lo, hi)
                if region.find(quote, k + 1) < 0:
                    a, b = a + k, a + k + len(quote)
        return Span(doc, doc, a, b)


def named_validity(panel):
    d = read(DEMO / "public_panel" / ("audit-" + panel.lower() + ".json"))
    return {z["id"]: z["classification"] for z in d["rows"]}


def scan_standard(panel, version, root, gold, validity=None, additional=None):
    docs = Documents(root / "corpus")
    g = Geometry(docs.texts)
    rows = []
    qs = read(gold)
    for q in qs:
        qid = q["id"]
        sourceproblem = (validity or {}).get(qid)
        facts = (additional or {}).get(qid, q["facts"])
        opt = []
        clusters = set()
        for f in facts:
            options = []
            if f.get("status", "available") == "available":
                for alt in [f.get("evidence", []), *f.get("alternatives", [])]:
                    if alt:
                        arr = [docs.span(e) for e in alt]
                        options.append(arr)
                        clusters.update(s.parent for s in arr)
            opt.append(options)
        record = g.analyze(opt)
        if sourceproblem and sourceproblem != "valid":
            record["geometryIfPublishedTargetsTrusted"] = record["geometry"]
            record["geometry"] = "unknown_source_key"
        rows.append(
            dict(
                panel=panel,
                version=version,
                id=qid,
                genre=q.get("genre"),
                kind=q.get("kind"),
                clusters=sorted(clusters),
                validity=sourceproblem,
                sourceKeySHA256=sha(gold.read_bytes()),
                **record,
            )
        )
    return rows


def compact_positions(s):
    p = [i for i, c in enumerate(s) if not c.isspace()]
    return "".join(s[i] for i in p), p


def map_mt(q, r, w, db, texts):
    c = next(c for c in r["contexts"] if c["id"] == w["upstreamPassage"])
    ident = c["id"].rsplit("-", 2)[0]
    domain = q["domain"]
    hit = db.execute("SELECT parent,body FROM docs WHERE domain=? AND id=?", (domain, ident)).fetchone()
    if not hit:
        return None
    parent, raw = hit
    doc = domain + "/" + ident
    texts[doc] = raw
    logical = domain + "/" + parent
    ct = c["text"]
    a, b = w["startChar"], w["endChar"]
    assert ct[a:b] == w["quote"]
    variants = [(ct, 0)]
    if c.get("title") and ct.startswith(c["title"] + "\n"):
        n = len(c["title"]) + 1
        variants.append((ct[n:], n))
    original_compact, positions = compact_positions(raw)
    for body, delta in variants:
        if a < delta:
            continue
        compact, _ = compact_positions(body)
        offset = original_compact.find(compact)
        if not compact or offset < 0 or original_compact.find(compact, offset + 1) >= 0:
            continue
        lo = offset + sum(not c.isspace() for c in body[: a - delta])
        hi = offset + sum(not c.isspace() for c in body[: b - delta])
        if hi <= lo:
            continue
        left, right = positions[lo], positions[hi - 1] + 1
        assert "".join(raw[left:right].split()) == "".join(w["quote"].split())
        return Span(logical, doc, left, right)
    return None


def mt(panel, db):
    root = BASE / "conversations" / panel
    refs = {r["id"]: r for r in read(root / "references.json")}
    texts = {}
    g = Geometry(texts)
    rows = []
    for q in read(root / "gold.json"):
        qid = q["id"]
        hist = 0
        opt = []
        unmapped = []
        clusters = set()
        for f in q["knownFacts"]:
            support = []
            good = True
            for w in f["evidence"]:
                if w["source"] == "history":
                    hist += 1
                    continue
                s = map_mt(q, refs[qid], w, db, texts)
                if s is None:
                    good = False
                    unmapped.append(w["upstreamPassage"])
                    continue
                support.append(s)
                clusters.add(s.parent)
            opt.append([support] if good else [])
        if not opt:
            record = dict(geometry="no_external_positive_witness", reason="conditional acceptance only")
        else:
            record = g.analyze(opt)
        if q["quality"] in {"reference_problem", "cannot_grade"}:
            record["geometryIfPublishedTargetsTrusted"] = record["geometry"]
            record["geometry"] = "unknown_source_key"
        rows.append(
            dict(
                panel="MTRAG-" + panel,
                version="verified-character",
                id=qid,
                genre=q["domain"],
                kind=q["kind"],
                validity=q["quality"],
                clusters=sorted(clusters),
                historyWitnesses=hist,
                unmapped=unmapped,
                sourceKeySHA256=sha((root / "gold.json").read_bytes()),
                **record,
            )
        )
    return rows


def generate(db_path):
    rows = []
    for version, key in [
        ("whole-lines", SOURCE / "gold.json"),
        ("verified-character", DEMO / "minimal_evidence/gold.json"),
        ("verified-question-composite", DEMO / "minimal_evidence/question-composite.json"),
    ]:
        rows.extend(scan_standard("Primary", version, SOURCE, key))
    root = BASE / "unscoped-fixture"
    rows.extend(scan_standard("Authored-unscoped", "whole-lines", root, root / "gold.json"))
    for p in ["A", "B", "C"]:
        root = BASE / "published" / p
        rows.extend(scan_standard("Published-" + p, "whole-lines", root, root / "gold.json", named_validity(p)))
        if p == "A":
            ad = {q["id"]: q["facts"] for q in read(DEMO / "scoped/finance-a-witnesses.json")["questions"]}
            rows.extend(scan_standard("Published-A", "with-finance", root, root / "gold.json", named_validity(p), ad))
    for p in ["U1", "U2"]:
        root = BASE / "unscoped" / p
        rows.extend(scan_standard(p, "whole-lines", root, root / "gold.json"))
    for p in ["A", "B"]:
        root = BASE / "hotpot" / p
        rows.extend(scan_standard("Hotpot-" + p, "publisher-sentences", root, root / "gold.json"))
        root = BASE / "longform" / p
        rows.extend(scan_standard("Longform-" + p, "publisher-no-coordinates", root, root / "gold.json"))
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    for p in ["A", "B"]:
        rows.extend(mt(p, db))
    db.close()
    summary = defaultdict(Counter)
    for r in rows:
        summary[r["panel"] + "/" + r["version"]][r["geometry"]] += 1
    save(OUT / "base-rows.json", rows)
    save(OUT / "base-summary.json", summary)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--database", type=Path, required=True)
    generate(cli.parse_args().database)
