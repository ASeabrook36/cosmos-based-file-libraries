"""Seal source-only geometry and cohort overlap before any performance join."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from .census import BASE, DEMO, HERE, OUT, SOURCE, Documents, Geometry, map_mt, read, save, sha
from .short_proof import fixtures

PREFERRED = {
    "Primary": "verified-question-composite",
    "Authored-unscoped": "whole-lines",
    "Published-A": "with-finance",
    "Published-B": "whole-lines",
    "Published-C": "whole-lines",
    "U1": "whole-lines",
    "U2": "whole-lines",
    **{"Hotpot-" + p: "publisher-sentences" for p in "AB"},
    **{"Longform-" + p: "publisher-no-coordinates" for p in "AB"},
    **{"MTRAG-" + p: "verified-character" for p in "AB"},
}
RANK = {
    "fits_190": 0,
    "fits_425_only": 1,
    "separated_within_document": 2,
    "over_425_dense_witness": 3,
    "within_document_distance_unresolved": 4,
    "multiple_documents": 5,
    "unknown": 6,
}


def selection_sources():
    roots = {
        "Primary": SOURCE,
        **fixtures(),
        **{"Hotpot-" + p: BASE / "hotpot" / p for p in "AB"},
        **{"Longform-" + p: BASE / "longform" / p for p in "AB"},
    }
    all_files = {}
    for panel, root in roots.items():
        corpus = root / "corpus"
        all_files[panel] = {str(s.relative_to(corpus)): sha(s.read_bytes()) for s in sorted(corpus.rglob("*.md"))}
    return roots, all_files


def best_key(x):
    g = x["geometry"]
    b = x.get("bestKnownProof", {})
    return (
        RANK.get(g, 9),
        b.get("documents", 999),
        b.get("tokenWidth") or 10**10,
        b.get("requiredUnionTokens", 10**10),
    )


def bind(r, candidates):
    orig = {k: v for k, v in r.items() if k not in ("bestKnownProof", "clusters")}
    orig["baseGeometry"] = r["geometry"]
    orig["baseWidth"] = r.get("shortestKnownSingleWindow")
    orig["clusters"] = r["clusters"]
    eligible = [r, *candidates]
    win = min(eligible, key=best_key)
    for k in ["geometry", "bestKnownProof", "minDocuments", "shortestKnownSingleWindow"]:
        if k in win:
            orig[k] = win[k]
    # Keep the absolute shortest known contiguous hull even when a different proof has a smaller union.
    ws = [z["shortestKnownSingleWindow"] for z in eligible if z.get("shortestKnownSingleWindow") is not None]
    if ws:
        orig["shortestKnownSingleWindow"] = min(ws)
    orig["acceptedSupplementaryProofs"] = len(candidates)
    orig["chosenSupplemental"] = win is not r
    if win is not r:
        orig["chosenProofId"] = win["proofId"]
    return orig


def add_public(extra):
    selection = read(OUT / "short-proof-selection.json")["items"]
    by = {(q["panel"], q["id"]): q for q in selection}
    decisions = read(OUT / "short-proof-verification.json")["decisions"]
    docpool = {p: Documents(r / "corpus") for p, r in fixtures().items()}
    for q in read(OUT / "short-proof-proposals.json")["rows"]:
        k = q["panel"], q["id"]
        case = by[k]
        d = docpool[k[0]]
        for p in q["proofs"]:
            if decisions.get(p["id"], {}).get("judgment") not in {"sufficient", "sufficient_inference"}:
                continue
            assert p["spans"] and not p["missing"] and all(s["document"] == case["document"] for s in p["spans"])
            spans = [d.span(s) for s in p["spans"]]
            extra[k].append(
                dict(proofId=p["id"], judgment=decisions[p["id"]]["judgment"], **Geometry(d.texts).analyze([[spans]]))
            )
    return by


def add_mt(extra, db):
    refs = {}
    gold = {}
    for p in "AB":
        refs[p] = {z["id"]: z for z in read(BASE / "conversations" / p / "references.json")}
        gold[p] = {z["id"]: z for z in read(BASE / "conversations" / p / "gold.json")}
    checks = read(OUT / "conversation-proof-verification.json")["decisions"]
    texts = {}
    unmapped = []
    for q in read(OUT / "conversation-proof-proposals.json")["rows"]:
        p, qid = q["panel"], q["id"]
        for alt in q["proofs"]:
            if checks.get(alt["id"], {}).get("judgment") not in {"sufficient", "sufficient_inference"}:
                continue
            spans = [map_mt(gold[p][qid], refs[p][qid], w, db, texts) for w in alt["spans"]]
            if any(s is None for s in spans):
                unmapped.append(alt["id"])
                continue
            extra["MTRAG-" + p, qid].append(
                dict(proofId=alt["id"], judgment=checks[alt["id"]]["judgment"], **Geometry(texts).analyze([[spans]]))
            )
    return unmapped


def components(rows):
    # Questions belong to one cluster when they share any known proof source, transitively.
    for panel in sorted({r["panel"] for r in rows}):
        group = [r for r in rows if r["panel"] == panel]
        links = {}

        def find(x, links=links):
            if x not in links:
                links[x] = x
            while links[x] != x:
                links[x] = links[links[x]]
                x = links[x]
            return x

        for r in group:
            q = "q/" + r["id"]
            for d in r["clusters"]:
                a, b = find(q), find("d/" + d)
                if a != b:
                    links[max(a, b)] = min(a, b)
        for r in group:
            r["cluster"] = panel + "/" + find("q/" + r["id"])


def finalize(db_path):
    rows = [r for r in read(OUT / "base-rows.json") if r["version"] == PREFERRED[r["panel"]]]
    extra = defaultdict(list)
    sel = add_public(extra)
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    missing = add_mt(extra, db)
    db.close()
    final = []
    roots, all_files = selection_sources()
    for r in rows:
        k = r["panel"], r["id"]
        z = bind(r, extra[k])
        if k in sel and not z["clusters"]:
            z["clusters"] = [sel[k]["document"]]
        final.append(z)
    components(final)
    source_overlap = []
    for a, b in combinations(all_files, 2):
        overlaps = set(all_files[a].values()) & set(all_files[b].values())
        if overlaps:
            source_overlap.append(dict(first=a, second=b, sharedWholeFiles=len(overlaps), hashes=sorted(overlaps)))
    authored = set(all_files["Authored-unscoped"].values())
    for r in final:
        r["sharesAuthoredSource"] = bool(
            r["panel"] in ("U1", "U2") and any(all_files[r["panel"]].get(d) in authored for d in r["clusters"])
        )
    counts = defaultdict(Counter)
    by_genre = defaultdict(lambda: defaultdict(Counter))
    for r in final:
        counts[r["panel"]][r["geometry"]] += 1
        by_genre[r["panel"]][r["genre"]][r["geometry"]] += 1
    save(
        OUT / "cohorts.json",
        dict(
            preferred=PREFERRED,
            counts=counts,
            byGenre=by_genre,
            originalSourceOverlaps=source_overlap,
            unmappableAcceptedConversationalProofs=missing,
        ),
    )
    save(OUT / "panel-files.json", all_files)
    save(OUT / "rows.json", final)
    external = [
        DEMO / "minimal_evidence" / "lock.json",
        DEMO / "fixture" / "gold.json",
        DEMO / "scoped" / "finance-a-witnesses.json",
        BASE / "conversations" / "locks.json",
        BASE / "scan-source-audit" / "audit.json",
        BASE / "unscoped" / "locks.json",
        *[DEMO / "public_panel" / ("audit-" + p + ".json") for p in "abc"],
        *[root / "gold.json" for root in roots.values()],
        *[BASE / "conversations" / p / "references.json" for p in "AB"],
    ]
    sources = {str(p.relative_to(HERE.parents[2])): sha(p.read_bytes()) for p in external}
    names = [
        "base-rows.json",
        "base-summary.json",
        "short-proof-selection.json",
        "short-proof-proposals.json",
        "short-proof-verification.json",
        "conversation-proof-selection.json",
        "conversation-proof-proposals.json",
        "conversation-proof-verification.json",
        "scan-rows.json",
        "cohorts.json",
        "panel-files.json",
        "rows.json",
    ]
    files = {n: sha((OUT / n).read_bytes()) for n in names}
    for p in [
        HERE / x
        for x in (
            "core.py",
            "census.py",
            "short_proof.py",
            "mt_proof.py",
            "finalize.py",
            "scans.py",
            "protocol.md",
            "short-proof-protocol.md",
            "outcome-protocol.md",
        )
    ]:
        files["generator/" + p.name] = sha(p.read_bytes())
    digest = sha(json.dumps([files, sources], sort_keys=True, separators=(",", ":")).encode())
    save(
        OUT / "source-lock.json",
        dict(
            sha256=digest,
            files=files,
            sourceFiles=sources,
            rows=len(final),
            thresholds=[190, 425],
            tokenizer="cl100k_base",
            preservesPreviouslySeenAggregateResults=True,
        ),
    )
    print(json.dumps(counts, indent=1))
    print("Source-only lock", digest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--database", type=Path, required=True)
    finalize(cli.parse_args().database)
