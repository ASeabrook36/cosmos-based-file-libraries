"""Return original passages, version-filtered passages, inventories or paired original edits."""

import argparse
import re
from collections import defaultdict
from contextlib import nullcontext
from itertools import chain, zip_longest
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.paper_tree.pack import subtract
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import lexical, materials, prepare, routing

ARMS = ("flat", "near", "filtered", "inventory", "differences")


def nearby(order, coordinates, scores):
    for i in order:
        span = coordinates[i]
        yield span
        neighbors = [j for j in (i - 1, i + 1) if 0 <= j < len(coordinates) and coordinates[j][0] == span[0]]
        if neighbors:
            yield coordinates[max(neighbors, key=lambda j: scores[j])]


def pack(docs, originals, spans, budget=1900, inventory=()):
    chunks = []
    seen = defaultdict(list)
    addresses = []
    if inventory:
        chunks.append(f"Inventory of distinct version labels for the matched source ({len(inventory)} entries).")
    for docno, a, b, snippet in inventory:
        card = f"[p{docno + 1}] {snippet}"
        if tokens("\n\n".join([*chunks, card])) > budget:
            break
        chunks.append(card)
        addresses.append([docno, a, b, "inventory"])
    for n, lo, hi in spans:
        if tokens("\n\n".join(chunks)) >= budget - 45:
            break
        for a, b in subtract(lo, hi, seen[n]):
            if not originals[n][a:b].strip():
                continue
            head = f"[p{n + 1}] {materials.header(docs[n])}\n"
            previous = "\n\n".join(chunks) + ("\n\n" if chunks else "")

            def length(end, prefix=previous + head, body=originals[n], start=a):
                return tokens(prefix + body[start:end])

            if length(b) > budget:
                low, high = a, b
                while low < high:
                    mid = (low + high + 1) // 2
                    if length(mid) <= budget:
                        low = mid
                    else:
                        high = mid - 1
                b = low
            if originals[n][a:b].strip():
                chunks.append(head + originals[n][a:b])
                addresses.append([n, a, b, "text"])
                seen[n].append((a, b))
    text = "\n\n".join(chunks)
    assert tokens(text) <= budget
    return dict(
        text=text,
        ranges=addresses,
        tokens=tokens(text),
        sha=prepare.digest(text),
        inventorySources=[[n, a, b] for n, a, b, _ in inventory],
    )


def interleave(order, spans, subsets):
    groups = [[j for j in order if spans[j][0] in s] for s in subsets]
    return list(dict.fromkeys(j for v in zip_longest(*groups) for j in v if j is not None))


def inventory_rows(question, docs, ids, strong_subject, order, spans, headers, originals):
    if not strong_subject:
        return []
    groups = defaultdict(list)
    for i in ids:
        groups[docs[i]["category"], docs[i]["series"]].append(i)
    first_doc = next((spans[i][0] for i in order if spans[i][0] in ids), None)
    if first_doc is None:
        return []
    # A named product may have many manual chapters for each release. A version occurs once in the inventory.
    index = {}
    series = (docs[first_doc]["category"], docs[first_doc]["series"])
    for i in [*groups[series], *ids]:
        index.setdefault(docs[i]["version"], i)

    def order_key(v):
        key = materials.ordinal(v)
        return key if key else ("text", v)

    items = sorted(index, key=order_key, reverse=bool(re.search(r"\b(latest|newest)\b", question, re.I)))
    rows = []
    for version in items:
        n = index[version]
        a, b = headers[n]
        # A compact display quotes a literal version field or heading. Connector-only values carry provenance.
        original = originals[n][a:b]
        loc = re.search(re.escape(version), original, re.I)
        label = original[loc.start() : loc.end()] if loc else version
        field = "printed version" if loc else "source file version"
        rows.append((n, a, b, f"{docs[n]['category']} {field} {label}"))
    return rows


def run(domain, evaluation="native"):
    dest = prepare.OUT / domain
    root = prepare.DATA / domain
    raw = dest
    lexical_only = evaluation == "source-bm25"
    index_inputs = raw / ("lock.json" if lexical_only else "index-lock.json")
    if not lexical_only:
        index_lock = study.read(index_inputs)
        assert index_lock["coordinates"] == study.filehash(raw / "coordinates.json.gz")
        assert index_lock["texts"] == study.filehash(root / "index-text.json.gz")
    docs = study.read(dest / "documents.json")
    questions = study.read(dest / ("questions.json" if evaluation == "native" else "audit-questions.json"))
    text = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
    coords = load(dest / "coordinates.json.gz")
    indexed = load(root / "index-text.json.gz")
    spans, edges = coords["spans"], coords["changes"]
    if evaluation != "native":
        dest = raw / evaluation
    study.write_once(
        dest / "reader-lock.json",
        dict(
            index=study.filehash(index_inputs),
            coordinates=study.filehash(raw / "coordinates.json.gz"),
            textInputs=study.filehash(root / "index-text.json.gz"),
            source=study.filehash(raw / "lock.json"),
            ranker="SQLite FTS5 BM25" if lexical_only else "MiniLM plus FTS5 BM25",
            files={
                p.name: study.filehash(p)
                for p in (Path(__file__), Path(routing.__file__), Path(materials.__file__), Path(lexical.__file__))
            },
            arms=list(ARMS),
            cap=1900,
        ),
    )
    rows = []
    costs = []
    index = lexical.Index if lexical_only else Hybrid
    with nullcontext(None) if lexical_only else DenseEncoder(root / "vector-cache.sqlite") as enc:
        base, change = index(indexed["flat"], enc), index(indexed["changes"], enc)
        try:
            for q in questions:
                start = perf_counter()
                question = q["question"]
                vector = enc.encode([question], cache=False)[0] if enc else None
                score = base.scores(question, vector)
                order = np.argsort(-score, kind="stable").tolist()
                post_rank = perf_counter()
                flat = pack(docs, text, (spans[i] for i in order))
                near = pack(docs, text, nearby(order, spans, score))
                after_common = perf_counter()
                listing, seek_changes, values = routing.intent(question, docs)
                ids, named = routing.subject(question, docs)
                sets = routing.version_groups(docs, ids, values)
                scoped = order
                if sets:
                    scoped = interleave(order, spans, sets)
                elif named and (listing or seek_changes):
                    set_ids = set(ids)
                    scoped = [i for i in order if spans[i][0] in set_ids]
                if not scoped:
                    scoped = order
                filtered = near if scoped is order else pack(docs, text, nearby(scoped, spans, score))
                inv = (
                    inventory_rows(question, docs, ids, named, order, spans, coords["headers"], text) if listing else []
                )
                manifest = pack(docs, text, nearby(scoped, spans, score), inventory=inv) if inv else filtered
                after_metadata = perf_counter()
                result = manifest
                used = []
                if seek_changes and not listing:
                    allowed = set(ids) if named else set(range(len(docs)))
                    change_scores = change.scores(question, vector)
                    candidates = []
                    for i in np.argsort(-change_scores, kind="stable").tolist():
                        (a, _, _), (b, _, _) = edges[i]
                        if a not in allowed or b not in allowed:
                            continue
                        if not routing.in_requested_interval(docs, a, b, sets):
                            continue
                        candidates.append(i)
                        if len(candidates) == 3:
                            break
                    # Changelogs already describe their own release. Keep a dated release-note hit as the opening.
                    first_doc = docs[spans[scoped[0]][0]]
                    if candidates and (first_doc["kind"] != "changelog" or not values):
                        used = candidates
                        leads = chain.from_iterable(edges[i] for i in used)
                        result = pack(docs, text, chain(leads, nearby(scoped, spans, score)))
                end = perf_counter()
                rows.append(
                    dict(
                        id=q["id"],
                        question=question,
                        views=dict(zip(ARMS, (flat, near, filtered, manifest, result), strict=True)),
                        route=dict(
                            named=named,
                            versions=values,
                            matchedVersionGroups=len(sets),
                            inventory=len(inv),
                            changeEdges=used,
                            changeIntent=seek_changes,
                        ),
                    )
                )
                costs.append(
                    dict(
                        id=q["id"],
                        commonHybridMs=1000 * (post_rank - start),
                        twoBaseRendersMs=1000 * (after_common - post_rank),
                        scopedAndInventoryMs=1000 * (after_metadata - after_common),
                        extraChangeMs=1000 * (end - after_metadata),
                    )
                )
        finally:
            base.db.close()
            change.db.close()
    store(dest / "packets.json.gz", rows)
    if not (dest / "search-cost.json").exists():
        study.qc.save(dest / "search-cost.json", costs)
    study.write_once(
        dest / "packets-lock.json",
        dict(source=study.filehash(dest / "reader-lock.json"), packets=study.filehash(dest / "packets.json.gz")),
    )
    print(domain, evaluation, len(rows), "frozen source packets", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("domain", choices=prepare.REVISIONS)
    cli.add_argument("--evaluation", choices=("native", "source-bm25", "source-hybrid"), default="native")
    args = cli.parse_args()
    run(args.domain, args.evaluation)
