"""Seal source-only reviewer decisions and reconstruct exact original quotes in private storage."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from freeze_study import BASE, PARTS, digest, load, sources
from materialize import evidence_gold, json_bytes, materialize, save


def received(work, area, name, ledger):
    folder = work / area / name
    meta = load(folder / "receipt.json")
    original = (folder / meta["output"]).read_bytes()
    events = folder / f"events-{meta['attempt']}.jsonl"
    assert digest(original) == meta["outputHash"] and digest(events.read_bytes()) == meta["eventsHash"]
    assert digest((folder / "input.txt").read_bytes()) == meta["inputHash"]
    ledger[f"{area}/{name}"] = {**meta, "guard": load(folder / "quota.json")}
    return load(folder / meta["output"])


def write_once(path, raw):
    if path.exists() and path.read_bytes() != raw:
        raise ValueError(f"Frozen file differs: {path}")
    save(path, raw)


def seal(work, dataset):
    corpus = sources(dataset)
    keys, ledger, decisions = [], {}, []
    for n, name in enumerate(PARTS):
        candidates = received(work, "authors", name, ledger)["cases"]
        ids = [f"W{n * 6 + i:02d}" for i in range(1, 7)]
        review = {r["id"]: r for r in received(work, "reviews", name, ledger)["reviews"]}
        assert len(candidates) == len(ids) == len(review) and set(review) == set(ids)
        repaired = {i for i in ids if review[i]["verdict"] == "repair"}
        certified = {}
        if repaired:
            certified = {r["id"]: r for r in received(work, "certification", name, ledger)["reviews"]}
            assert set(certified) == repaired
        for id_, draft in zip(ids, candidates, strict=True):
            r = review[id_]
            confirmation = certified.get(id_, {}).get("verdict")
            use = r["verdict"] == "accept" or (r["verdict"] == "repair" and confirmation == "accept")
            decisions.append(
                {"id": id_, "firstReviewer": r["verdict"], "secondReviewerOfRepair": confirmation, "included": use}
            )
            if not use:
                continue
            row = draft if r["verdict"] == "accept" else r["case"]
            claims = []
            for j, c in enumerate(row["claims"], 1):
                assert bool(c["abstention"]) != bool(c["evidence"])
                assert not any("quote" in e for e in c["evidence"])
                claim = {"id": f"{id_}C{j}", "fact": c["fact"], "evidence": c["evidence"]}
                if c["abstention"]:
                    claim["abstention"] = True
                claims.append(claim)
            assert claims
            keys.append(
                {
                    "id": id_,
                    "question": row["question"],
                    "category": row["category"],
                    "unanswerable": all(c.get("abstention", False) for c in claims),
                    "claims": claims,
                }
            )
    assert len({k["question"] for k in keys}) == len(keys)
    if not 20 <= len(keys) <= 30:
        raise ValueError("Too few certified questions: another blind adjudication round is required before freezing")
    expected = evidence_gold(keys, corpus)
    qs = [{n: r[n] for n in ("id", "question")} for r in keys]
    receipts = {
        "procedure": "Four authors saw designated publisher articles only. Four independent reviewers saw all six "
        "complete original texts in a deduplicated, line-addressed serialization. A fresh reviewer checked each "
        "repaired key. Unresolved repairs and rejections are withheld prior to retrieval. Accepted original "
        "keys and independently confirmed repairs are used. Inputs, raw output, events and quota snapshots "
        "are archived privately at the recorded SHA-256 values.",
        "decisions": decisions,
        "calls": ledger,
    }
    manifest = {
        "study": "Historical WCA Regulations and Guidelines",
        "version": "1",
        "frozen": "2026-12-03",
        "documents": {e["name"]: e["sha256"] for e in load(BASE / "sources.json")},
        "questionsSHA256": digest(json_bytes(qs)),
        "goldSHA256": digest(json_bytes(expected)),
        "categoryCounts": dict(Counter(k["category"] for k in keys)),
        "requiredFacts": sum(len(k["claims"]) for k in keys),
        "reviewReceiptsSHA256": digest(json_bytes(receipts)),
        "coordinateOnlyGoldSHA256": digest(json_bytes(keys)),
        "method": "Unfamiliar publisher source test. Four isolated authors, blind full-library review of every case, "
        "fresh review of repairs. Every accepted positive claim has original source coordinates. Real publisher "
        "bytes, original title and edition at line 3, opaque stable names. No retrieval observed before this freeze.",
    }
    for name, v in (
        ("gold-references.json", keys),
        ("questions.json", qs),
        ("review-receipts.json", receipts),
        ("manifest.json", manifest),
    ):
        write_once(BASE / name, json_bytes(v))
    materialize(dataset)
    print(f"Frozen {len(qs)} questions; {len(ledger)} isolated calls; manifest {digest(json_bytes(manifest))}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--dataset", type=Path, required=True)
    a = p.parse_args()
    seal(a.work, a.dataset)
