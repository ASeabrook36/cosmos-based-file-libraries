"""Trace served conversation excerpts back to verified original character proofs, including alternatives."""

import argparse
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.conversation.packets import Collection, key, squash, upstream
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import map_mt
from demo.library_transfer.geometry.coverage import GEOMETRY_SEAL
from demo.library_transfer.minimal_evidence.exposure import packet_ranges
from demo.library_transfer.reader.engine import tokens


def full_proof(alternatives, intervals, text):
    """Accept any verified alternative; gaps may contain only whitespace from the original."""
    def covers(s):
        needed = s.a
        body = text[s.segment]
        for a, b in sorted(intervals.get(s.segment, ())):
            if b <= needed:
                continue
            if a >= s.b or body[needed:a].strip():
                break
            needed = max(needed, b)
            if needed >= s.b:
                return True
        return not body[needed:s.b].strip()

    return any(all(covers(s) for s in alternative) for alternative in alternatives)


def available_at_intake(q, collection, published):
    """Replay the frozen reader's candidate pools without consulting answer labels."""
    original = defaultdict(list)
    published_rows = set()
    for address, excerpt in published:
        ident, lo, hi = collection.original_span(address, excerpt)
        original[q["domain"] + "/" + ident].append((lo, hi))
        published_rows.update(collection.touching(ident, lo, hi))
    local_rows = set(collection.lexical(squash(q)))
    seeds = published_rows | local_rows
    expanded = seeds | {n for row in seeds for n in collection.context(row) if n is not None}

    def ranges(rows):
        intervals = defaultdict(list)
        for row in rows:
            ident, a, b = collection.db.execute(
                "SELECT id,start,end FROM chunks WHERE rowid=? AND domain=?", (row, q["domain"])
            ).fetchone()
            intervals[q["domain"] + "/" + ident].append((a, b))
        return intervals

    return dict(publisherTop5=original, publisherBlocks=ranges(published_rows), lexicalTop10=ranges(local_rows),
                unionSeeds=ranges(seeds), unionWithNeighbors=ranges(expanded))


def direct_ranges(domain, packet, db, records):
    """Reopen each compact handle at the original bytes and verify the exact displayed response."""
    intervals = defaultdict(list)
    cards = []
    for number, piece in enumerate(packet["sources"], 1):
        ident = piece["record"]
        if (domain, ident) not in records:
            title, body = db.execute("SELECT title,body FROM docs WHERE domain=? AND id=?", (domain, ident)).fetchone()
            records[domain, ident] = title, body, hashlib.sha256(body.encode()).hexdigest()
        title, body, digest = records[domain, ident]
        a,b = piece["a"],piece["b"]
        assert digest == piece["revision"] and 0 <= a < b <= len(body)
        segment = domain + "/" + ident
        prefix = title + "\n" if title and not intervals[segment] else ""
        cards.append(f"[{number}] " + prefix + body[a:b])
        intervals[segment].append((a,b))
    rendered = "\n\n".join(cards)
    assert hashlib.sha256(rendered.encode()).hexdigest() == packet["renderedSHA256"]
    assert tokens(rendered) == packet["tokens"] <= 900
    return intervals


def score(panel, db, published, extra=None):
    rec = study.RECORDS
    proof_dir = rec / "evidence-geometry"
    seal = study.read(proof_dir / "source-lock.json")
    assert seal["sha256"] == GEOMETRY_SEAL

    def proven(name):
        p = proof_dir / name
        assert study.filehash(p) == seal["files"][name]
        return study.read(p)

    geometry_rows = [q for q in proven("rows.json") if q["panel"] == "MTRAG-" + panel]
    geo = {q["id"]: q["geometry"] for q in geometry_rows}
    valid = {"fits_190", "fits_425_only", "separated_within_document", "multiple_documents", "over_425_dense_witness"}
    checks = proven("conversation-proof-verification.json")["decisions"]
    proposals = proven("conversation-proof-proposals.json")["rows"]
    src = rec / "conversations" / panel

    def original(name):
        p = src / name
        expected = (
            {q["sourceKeySHA256"] for q in geometry_rows}
            if name == "gold.json"
            else {seal["sourceFiles"][str(p.relative_to(study.ROOT))]}
        )
        assert expected == {study.filehash(p)}
        return {r["id"]: r for r in study.read(p)}

    refs = original("references.json")
    keys = original("gold.json")
    queries = {q["id"]: q for q in study.read(src / "queries.json")}
    text = {}
    proof = defaultdict(list)

    def add(i, spans):
        mapped = [map_mt(keys[i], refs[i], w, db, text) for w in spans if w.get("source") != "history"]
        if mapped and all(s is not None for s in mapped):
            proof[i].append(mapped)

    for q in keys.values():
        add(q["id"], [w for fact in q["knownFacts"] for w in fact["evidence"]])
    for q in proposals:
        if q["panel"] == panel:
            for alt in q["proofs"]:
                if checks.get(alt["id"], {}).get("judgment") in {"sufficient", "sufficient_inference"}:
                    add(q["id"], alt["spans"])
    stage = study.root_for("conversation-" + panel.lower())
    design, packets = study.verify_seal(stage)
    fixture = study.ROOT / design["fixture"]
    projection = study.read(fixture / "source-map.json")
    docs = {}
    labels = {}
    starts = {}
    for label, k in projection.items():
        p = fixture / "corpus" / label
        s = p.read_bytes().decode()
        title, raw = db.execute(
            "SELECT title,body FROM docs WHERE domain=? AND id=?", (k["domain"], k["record"])
        ).fetchone()
        part = raw[k["start"] : k["end"]]
        assert study.qc.digest(part.encode()) == k["originalSliceSHA256"]
        prefix = ("# " + title.replace("\n", " ") + "\n\n") if title else ""
        assert s == prefix + part
        docs[label] = (s.splitlines(), study.filehash(p))
        positions = []
        off = 0
        for line in s.splitlines(keepends=True):
            positions.append(off)
            off += len(line)
        starts[label] = positions
        labels[label] = (k["domain"] + "/" + k["record"], len(prefix), k["start"])
    rawrows = []
    original_records = {}
    for i, q in packets.items():
        arms = {}
        question = queries[i]
        pk = key(question["domain"], [*question["history"], {"speaker": "user", "text": question["question"]}])
        raw = available_at_intake(question, Collection(db, question["domain"]), published[pk])
        assert geo[i] not in valid or proof[i]
        stages = {name: full_proof(proof[i], available, text) if geo[i] in valid else None
                  for name, available in raw.items()}
        for arm in design["arms"]:
            intervals = defaultdict(list)
            for (loc, n), pieces in packet_ranges(q[arm], docs).items():
                seg, prefix, start = labels[loc]
                off = starts[loc][n - 1]
                for lo, hi in pieces:
                    a = max(prefix, off + lo)
                    b = off + hi
                    if b > a:
                        intervals[seg].append((start + a - prefix, start + b - prefix))
            arms[arm] = full_proof(proof[i], intervals, text) if geo[i] in valid else None
            assert not arms[arm] or stages["unionWithNeighbors"], (i, arm)
        assert not stages["publisherTop5"] or stages["publisherBlocks"]
        assert not stages["publisherBlocks"] or stages["unionSeeds"]
        assert not stages["lexicalTop10"] or stages["unionSeeds"]
        assert not stages["unionSeeds"] or stages["unionWithNeighbors"]
        if extra:
            for arm, new_packet in extra[i]["arms"].items():
                intervals = direct_ranges(question["domain"], new_packet, db, original_records)
                arms[arm] = full_proof(proof[i], intervals, text) if geo[i] in valid else None
                assert not arms[arm] or stages["unionWithNeighbors"]
        rawrows.append(
            dict(id=i, geometry=geo[i], domain=keys[i]["domain"], answerability=refs[i]["answerability"],
                 arms=arms, candidateStages=stages)
        )
    summary = {}
    for arm in rawrows[0]["arms"]:
        a = [row["arms"][arm] for row in rawrows]
        summary[arm] = dict(complete=sum(v is True for v in a), scorable=sum(v is not None for v in a), all=len(a))
    return {
        "panel": panel,
        "sourceSeal": GEOMETRY_SEAL,
        "stageSeal": study.filehash(stage / "freeze.json"),
        "summary": summary,
        "candidateStages": {k: sum(row["candidateStages"][k] is True for row in rawrows) for k in rawrows[0]["candidateStages"]},
        "rows": rawrows,
    }


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--db", required=True, type=Path)
    c.add_argument("--full-rag", required=True, type=Path)
    c.add_argument("--extra-dir", type=Path)
    c.add_argument("--out", required=True, type=Path)
    args = c.parse_args()
    db = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        published = upstream(args.full_rag)
        extra = {}
        if args.extra_dir:
            lock = study.read(args.extra_dir / "lock.json")
            assert lock["method"] == study.filehash(study.TRIAL / "parent_packing/search.py")
            assert lock["protocol"] == study.filehash(study.TRIAL / "parent_packing/protocol.md")
            extra = {p: {r["id"]: r for r in study.read(args.extra_dir / (p + ".json"))} for p in "AB"}
        result = {p: score(p, db, published, extra.get(p)) for p in "AB"}
    finally:
        db.close()
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print({p: (rows["candidateStages"], rows["summary"]) for p, rows in result.items()})
