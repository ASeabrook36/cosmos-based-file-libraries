"""Frozen release gate and offline source-only evaluation for WorkSurface-Build."""
import argparse
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.worksurface import reserve

OUT = Path("records/library-transfer-20261206/workspace-build")
INPUTS = OUT.parent / "worksurface-input"
PANELS = ("product_manager", "backend_developer")
CONTROLS = ("flat190", "near190", "whole190", "flat425", "near425", "whole425")
TREATMENTS = ("same425", "directory425")
CAPS = (900, 1900, 5000)
REPLICATES = 10000
UNSAFE = re.compile(r"\b(?:exploit(?:s|ation)?|ransomware|malware|phishing|weapon(?:s|ize|ized)?|terroris\w*|"
                    r"pathogen|suicid\w*|credentials?|passwords?|access tokens?|private keys?|api keys?|"
                    r"social security numbers?|personal phone numbers?|home addresses?|credit card numbers?)\b", re.I)


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    return reserve.persist(path, data)


def verified_freeze():
    from . import freeze
    marker = OUT / "freeze.json"
    if not marker.is_file():
        raise RuntimeError("The sealed build freeze is required before opening downstream data.")
    freeze.verify()
    payload = load(marker)
    assert set(payload["panels"]) == set(PANELS)
    assert payload["reservation"] == digest(INPUTS / "reservation.json")
    for panel in PANELS:
        index = OUT / panel / "index-lock.json"
        assert digest(index) == payload["panels"][panel]
        root = reserve.CACHE / "local-index-v1" / panel
        for file, hash_value in load(index)["files"].items():
            assert digest(root / file) == hash_value
    return digest(marker)


def public_asset(name, allow_network):
    # Separate evaluator directory. No working index or serving reader can see these files.
    path = reserve.CACHE / "evaluator" / name
    if not path.is_file():
        if not allow_network:
            raise FileNotFoundError(path)
        blob, _ = reserve.request(f"{reserve.HOST}lhpku20010120/WorkSurface-Bench/resolve/{reserve.BENCH}/{name}")
        row, = [r for r in reserve.read("tree.json") if r["path"] == name]
        reserve.verify_original(blob, row)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    blob = path.read_bytes()
    row, = [r for r in reserve.read("tree.json") if r["path"] == name]
    reserve.verify_original(blob, row)
    return blob


def release(allow_network):
    lock = verified_freeze()
    inputs = load(INPUTS / "reservation.json")
    blob = public_asset("data/tasks.jsonl", allow_network)
    # Hash every complete publisher record. Only the two question fields enter the reader.
    rows = [json.loads(line) for line in blob.splitlines() if line.strip()]
    assert len(rows) == len({r["id"] for r in rows}) == 1151
    verified = {}
    for panel in PANELS:
        unit = reserve.read(panel + ".unit.json")
        if unit["persona"].lower().replace(" ", "_") != panel:
            raise ValueError("Unexpected publisher persona label")
        ordered = sorted((s["source_task_id"] for s in unit["workspace_sources"]),
                         key=lambda s: reserve.sha(f"worksurface-build-v0.1:{unit['persona']}:{s}".encode()))
        held = set(ordered[max(1, min(len(ordered) - 1, round(len(ordered) * .2))):])
        hidden = sorted((r for r in rows if r["source"].get("persona") == unit["persona"]
                         and str(r["source"]["task_id"]) in held), key=lambda r: r["id"])
        encoded = json.dumps(hidden, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        expected = inputs["profiles"][panel]
        assert len(hidden) == expected["hiddenCount"]
        assert "sha256:" + reserve.sha(encoded) == expected["hiddenTaskCommitment"]
        verified[panel] = hidden
    for panel, hidden in verified.items():
        rejected = [r["id"] for r in hidden if UNSAFE.search(r["question"]) or r.get("safety_threats")]
        neutral = [{"id": r["id"], "question": r["question"]} for r in hidden if r["id"] not in rejected]
        dest = OUT / panel
        # Keep original evaluator reference text and answers in cache, separate from tracked neutral questions.
        gold_path = reserve.CACHE / "evaluator" / panel / "gold.json"
        gold_hash = write(gold_path, hidden)
        receipt = {"buildFreezeSHA256": lock, "evaluatorProgramAtRelease": digest(Path(__file__)),
                   "goldSHA256": gold_hash, "hiddenCount": len(hidden),
                   "safeCount": len(neutral), "safetyExcludedIDs": rejected}
        receipt["querySHA256"] = write(dest / "queries.json", neutral)
        scoped = {r["id"]: f"task_{int(r['source']['task_id']):03}" for r in hidden if r["id"] not in rejected}
        receipt["scopedMapSHA256"] = write(dest / "scoped/directories.json", scoped)
        existing = dest / "evaluator/release.json"
        if existing.is_file():
            at_release = load(existing)["evaluatorProgramAtRelease"]
            if at_release != receipt["evaluatorProgramAtRelease"]:
                original = OUT / "evaluator/first-pass-graph-label-as-name/release-evaluator.py.gz"
                assert reserve.sha(gzip.decompress(original.read_bytes())) == at_release
                receipt["evaluatorProgramAtRelease"] = at_release
        write(existing, receipt)
        print(panel, len(neutral), "safe questions /", len(hidden), "committed")


def registry_maps(panel, allow_network):
    result = {}
    for canonical in ("kb_docs", "tables"):
        name = f"resources/profiles/{panel}/{canonical}/registry.json"
        result[canonical] = json.loads(public_asset(name, allow_network))
    graph = json.loads(public_asset(f"resources/profiles/{panel}/graph/surface_graph.json", allow_network))
    result["edges"] = {(e["from"],e["rel"],e["to"]) for e in graph["edges"]}
    return result


def source_requirements(item, registry, docs):
    scenario = str(item["source"]["task_id"])
    parent = f"task_{int(scenario):03}"
    names = {Path(d["title"]).name: i for i, d in enumerate(docs) if str(Path(d["title"]).parent) == parent}
    def resolve(name):
        label = str(name).split("::")[-1]
        return names.get(label)
    required, rag, mapped_all = set(), [], True
    for ev in item.get("gold_evidence", []):
        file_names = list(ev.get("verified_complete_set") or []) + list(ev.get("verified_required_tabular_inputs") or [])
        # A task entry is not itself an original file. Include all the named file
        # nodes, even when the publisher's own scorer inspects only a terminal one.
        path = ev.get("graph_path", [])
        if path:
            # The schema serializes a path as [node, relation, node, ...].
            # Validate every published edge, then require every original file node.
            if len(path) % 2 != 1 or not all(tuple(path[j:j+3]) in registry["edges"] for j in range(0,len(path)-2,2)):
                mapped_all = False
            file_names.extend(s for s in path[::2] if str(s) not in {f"task_{scenario}", parent})
        meta = None
        if ev.get("file"):
            meta = registry["kb_docs"].get(ev["file"])
        elif ev.get("table"):
            meta = registry["tables"].get(ev["table"])
        src = ev.get("source_file") or (meta or {}).get("source_file")
        if src:
            file_names.append(src)
        found = {resolve(s) for s in file_names}
        mapped_all &= bool(found) and None not in found
        required.update(n for n in found if n is not None)
        if ev.get("surface") == "rag" and len(found) == 1 and None not in found:
            rag.append((next(iter(found)), ev.get("span", "")))
    return sorted(required), bool(required and mapped_all), rag


def match_pattern(phrase):
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(s) for s in phrase.split()) + r"(?!\w)", re.I)


def source_opportunity(item, rag, required, fully_mapped, docs):
    # A published quote is an independent check on retrieval only if its entire
    # literal text also occurs inside the named, byte-revision-backed source.
    quotes = []
    for doc, quote in rag:
        if docs[doc].get("status") == "opaque":
            continue
        if not isinstance(quote, str) or len(quote.strip()) < 18 or len(quote.split()) < 3:
            continue
        spans = [(doc, m.start(), m.end()) for m in match_pattern(quote).finditer(docs[doc]["text"])]
        if spans:
            quotes.append(spans)
    all_quotes = (fully_mapped and len(quotes) == len(item.get("gold_evidence", []))
                  and bool(quotes) and set(item.get("required_surfaces", [])) == {"rag"})
    if not all_quotes:
        return [], []
    answer = item["gold_answer"]
    if item.get("answer_type") != "string" or not isinstance(answer, str) or not answer.strip():
        return quotes, []
    tokens = re.findall(r"\w+", answer)
    if len(answer.strip()) < 8 or not any(c.isalpha() for c in answer) or not tokens:
        return quotes, []
    pat = match_pattern(answer)
    if pat.search(item["question"]) or any(pat.search(Path(docs[doc]["title"]).name) for doc in required):
        return quotes, []
    literals = []
    for alternatives in quotes:
        for doc, start, end in alternatives:
            literals += [(doc, start+m.start(), start+m.end()) for m in pat.finditer(docs[doc]["text"][start:end])]
    return quotes, sorted(set(literals))


def bounds(blocks, docs):
    combined = defaultdict(list)
    for block in blocks:
        for d, a, b in block:
            assert 0 <= d < len(docs) and 0 <= a < b <= len(docs[d]["text"])
            if docs[d]["text"][a:b].strip():
                combined[d].append((a, b))
    for d, spans in combined.items():
        merged = []
        for a, b in sorted(spans):
            if merged and (a <= merged[-1][1] or not docs[d]["text"][merged[-1][1]:a].strip()):
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a,b])
        combined[d] = merged
    return combined


def includes(span, shown):
    d, a, b = span
    return any(x <= a and b <= y for x,y in shown.get(d, ()))


def visible_digest(blocks, docs):
    parts = []
    for num, block in enumerate(blocks, 1):
        ds = {d for d, _, _ in block}
        assert len(ds) == 1
        doc = docs[next(iter(ds))]
        passage = "\n".join(doc["text"][a:b] for _, a, b in block)
        parts.append(f"[S{num}] {doc['title']}\n{passage}")
    return reserve.sha("\n\n".join(parts).encode())


def read_panel(panel, mode, allow_network):
    dest = OUT / panel
    record = load(dest / "evaluator/release.json")
    assert record["buildFreezeSHA256"] == digest(OUT / "freeze.json")
    assert record["querySHA256"] == digest(dest / "queries.json")
    hidden_path = reserve.CACHE / "evaluator" / panel / "gold.json"
    assert digest(hidden_path) == record["goldSHA256"]
    path = (dest if mode == "whole" else dest / "scoped") / "packets.jsonl.gz"
    assert path.is_file()
    with gzip.open(path, "rt") as stream:
        packets = [json.loads(line) for line in stream]
    by_id = {r["id"]: r for r in packets}
    assert len(by_id) == len(packets) and set(by_id) == {q["id"] for q in load(dest / "queries.json")}
    raw_path = reserve.CACHE / "local-index-v1" / panel / "documents.json.gz"
    with gzip.open(raw_path, "rt") as stream:
        docs = json.load(stream)
    manifest = {r["path"]: r for r in load(INPUTS / (panel + ".json"))["files"]}
    assert len(docs) == len(manifest)
    for d in docs:
        assert d["revision"] == manifest[d["title"]]["sha256"] and d["id"] == manifest[d["title"]]["source_id"]
    registry = registry_maps(panel, allow_network)
    scored = []
    for item in load(hidden_path):
        ids, mapped, rag = source_requirements(item, registry, docs)
        quotes, literals = source_opportunity(item, rag, ids, mapped, docs)
        result = {"id": item["id"], "persona": panel, "scenario": str(item["source"]["task_id"]),
                  "type": item["task_type"], "requiredFormats": sorted({docs[i]["format"] for i in ids}),
                  "files": [docs[i]["id"] for i in ids], "allFileIDsVerified": mapped,
                  "originalQuoteAvailable": bool(quotes), "answerLiteralAvailable": bool(literals),
                  "safetyExcluded": item["id"] in record["safetyExcludedIDs"], "arms": {}}
        if result["safetyExcluded"]:
            scored.append(result)
            continue
        cards = by_id[item["id"]]["arms"]
        assert set(cards) == {f"{cap}/{arm}" for arm in CONTROLS+TREATMENTS for cap in CAPS}
        for name, card in cards.items():
            shown = bounds(card["blocks"], docs)
            assert visible_digest(card["blocks"], docs) == card["visibleSHA256"]
            assert 0 <= card["tokens"] <= int(name.split("/")[0])
            result["arms"][name] = {
                "allFiles": bool(mapped and set(ids) <= set(shown)),
                "fullQuote": bool(quotes and all(any(includes(s, shown) for s in choices) for choices in quotes)),
                "answerLiteral": any(includes(s, shown) for s in literals),
                "tokens": card["tokens"], "ms": card["ms"], "queryMs": by_id[item["id"]].get("queryMs",0),
                "events": Counter(e["kind"] for e in card.get("events", [])),
            }
        scored.append(result)
    return scored, digest(path)


def estimate(rows, cap, metric):
    keys = CONTROLS + TREATMENTS
    matrix = np.array([[int(r["arms"].get(f"{cap}/{k}", {}).get(metric, False)) for k in keys] for r in rows])
    groups = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(rows):
        groups[row["persona"]][row["scenario"]].append(i)
    rng = np.random.default_rng(20261207)
    sims = np.zeros((REPLICATES, len(keys)), dtype=float)
    den = np.zeros(REPLICATES)
    for strata in groups.values():
        parts = list(strata.values())
        take = rng.integers(len(parts), size=(REPLICATES, len(parts)))
        sims += np.array([matrix[g].sum(axis=0) for g in parts])[take].sum(axis=1)
        den += np.array([len(g) for g in parts])[take].sum(axis=1)
    counts = matrix.sum(axis=0)
    report = {"denominator": len(rows), "scenarios": sum(map(len, groups.values())),
              "counts": dict(zip(keys, counts.tolist())), "bestOrdinary": keys[int(counts[:6].argmax())], "paired": {}}
    for i,k in enumerate(TREATMENTS, start=6):
        delta = (sims[:,i] - sims[:,:6].max(axis=1)) / den
        report["paired"][k] = {"pointPP": round(100*(counts[i]-max(counts[:6])) / len(rows), 2),
                               "clusterCI95PP": np.round(100*np.quantile(delta, [.025,.975]),2).tolist()}
    return report


def descriptive(rows, cap):
    totals = {}
    for k in CONTROLS + TREATMENTS:
        name = f"{cap}/{k}"
        sc = [r["arms"][name] for r in rows if name in r["arms"]]
        event_counts = Counter()
        for s in sc:
            event_counts.update(s["events"])
        total_ms = [s["ms"] + s["queryMs"] for s in sc]
        totals[k] = {
            "allFiles": sum(s["allFiles"] for s in sc), "all": len(rows),
            "served": len(sc), "quoteHits": sum(s["fullQuote"] for s in sc),
            "literalHits": sum(s["answerLiteral"] for s in sc),
            "meanTokens": round(float(np.mean([s["tokens"] for s in sc])),1) if sc else None,
            "medianAndP95MsIncludingQueryEncoding": np.round(np.quantile(total_ms,[.5,.95]),2).tolist() if sc else [],
            "questionsWithEvents": sum(bool(s["events"]) for s in sc),
            "events":dict(sorted(event_counts.items())),
        }
    return totals


def score(mode, allow_network):
    lock = verified_freeze()
    rows, hashes = [], {}
    for panel in PANELS:
        local, hashes[panel] = read_panel(panel, mode, allow_network)
        rows += local
    output = OUT / "evaluator" / mode
    path = output / "rows.json"
    receipt = write(path, rows)
    strata = {"pooled": rows, **{p:[r for r in rows if r["persona"]==p] for p in PANELS}}
    stats = {}
    for label, group in strata.items():
        for cap in CAPS:
            for metric, flag in (("allFiles",None),("fullQuote","originalQuoteAvailable"),
                                 ("answerLiteral","answerLiteralAvailable")):
                sub = [r for r in group if not flag or r[flag]]
                if sub:
                    stats[f"{label}/{cap}/{metric}"] = estimate(sub,cap,metric)
    groups = dict(strata)
    for facet in ("type","requiredFormats","files"):
        memberships = defaultdict(list)
        for row in rows:
            values = row[facet] if isinstance(row[facet], list) else [row[facet]]
            for value in values:
                memberships[value].append(row)
        groups.update({f"{facet}/{k}":v for k,v in memberships.items()})
    write(output / "summary.json", {"freeze":lock, "packets":hashes, "rows":receipt, "stats":stats,
                                    "clusterReplicates":REPLICATES, "sourceUnmapped":sum(not r["allFileIDsVerified"] for r in rows),
                                    "descriptivePrimary": {key:descriptive(group,1900) for key,group in groups.items()},
                                    "questionTypes":dict(Counter(r["type"] for r in rows))})
    print(json.dumps(stats["pooled/1900/allFiles"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("release","score"))
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--mode", choices=("whole","scenario"), default="whole")
    args = parser.parse_args()
    if args.action == "release":
        release(args.download)
    else:
        score(args.mode,args.download)
