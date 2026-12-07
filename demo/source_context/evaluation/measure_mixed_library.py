"""Measure source acquisition in a full mixed library, with native cell locations stable across sampled snapshots."""

import argparse
import gc
import json
import re
import time
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

from fli_demo.file_library_mcp import FileLibraryServer
from fli_demo.native_source import load_map, sha
from fli_demo.section_mcp import encoded
from fli_demo.worksheet_grid_mcp import label_hits

HERE = Path(__file__).resolve().parents[1]
LIB = HERE / "libraries"
COHORTS = ("main", "confirm", "reserve", "mixed", "census", "native-travel", "zip-collisions")
MODES = ("passages", "local_labels", "typed_followup")


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


@lru_cache(maxsize=64)
def row_mapping(original, target, doc):
    a, b = original / "corpus" / doc, target / "corpus" / doc
    source, destination = a.read_bytes(), b.read_bytes()
    first, last = source.decode().splitlines(), destination.decode().splitlines()
    if sha(source) == sha(destination):
        return {n: n for n in range(1, len(first) + 1)}
    source_map, dest_map = load_map(original, doc), load_map(target, doc)
    assert source_map["sourceSHA256"] == dest_map["sourceSHA256"] and dest_map["selection"] == "complete"

    def positions(m):
        return {
            (physical + i, left, right, role): start + i
            for start, end, physical, left, right, role, _ in m["ranges"]
            for i in range(end - start + 1)
        }

    from_rows, to_rows = positions(source_map), positions(dest_map)
    translation = {old: to_rows[native] for native, old in from_rows.items()}
    # Dividers and canonical blank lines carry formatting only; all native source cells must match exactly.
    for n, content in enumerate(first, 1):
        if n in translation:
            assert content == last[translation[n] - 1]
        elif content.strip() and not re.fullmatch(r"[\s|:\-]+", content):
            raise ValueError(f"Unmapped original cell in {doc} line {n}")
    return translation


def originals(case, origin, target):
    required = {}
    for claim in case["claims"]:
        if claim.get("abstention"):
            continue
        evidence = set()
        for e in claim["evidence"]:
            doc = e["file"]
            mapping = row_mapping(origin, target, doc)
            evidence.update((doc, mapping[n]) for n in range(e["start"], e["end"] + 1) if n in mapping)
        if evidence:
            required[claim["id"]] = evidence
    return required


def additional(server, query, base):
    if server.keys and (key := server.keys.key_in_query(query)):
        field, value, year = key
        packet = server.call("lookup_rows", {"field": field, "value": value, **({"fiscal_year": year} if year else {})})
        if packet["match"]["matchedRows"]:
            return "lookup_rows", packet
    if server.grid and label_hits(query, server.grid.labels):
        # A source match or an explicitly named workbook qualifies this second search.
        if any(x["document"] in server.grid.grids for x in base["sources"]) or re.search(r"\bworkbook\b", query, re.I):
            return "search_worksheet", server.call("search_worksheet", {"query": query})
    return None, None


def timed(f):
    t = time.perf_counter_ns()
    result = f()
    return result, (time.perf_counter_ns() - t) / 1e6


def acquire(server, q):
    plain, pt = timed(lambda: server.library.search(q))
    local, lt = timed(lambda: server.call("search_passages", {"query": q}))
    assert plain["sources"] == local["sources"][: len(plain["sources"])]
    (tool, more), et = timed(lambda: additional(server, q, local))
    return [
        (MODES[0], [plain], pt, None),
        (MODES[1], [local], lt, None),
        (MODES[2], [local, more] if more else [local], lt + et, tool),
    ]


def measure(name, path, sets):
    engine, cold_ms = timed(lambda: FileLibraryServer(path / "corpus", "library"))
    out = []
    for group in sets:
        source = LIB / group
        questions = read(source / "evaluation/questions.json")
        gold = {x["id"]: x for x in read(source / "evaluation/gold.json")}
        for case in questions:
            # Retrieval receives exactly the user question, without the cohort, metrics, answer or annotations.
            trajectories = acquire(engine, case["question"])
            required = originals(gold[case["id"]], source, path)
            for method, packets, time_ms, extra in trajectories:
                rows = [r for p in packets for r in p["sources"]]
                seen = {(r["document"], n) for r in rows for n in range(r["start_line"], r["end_line"] + 1)}
                out.append(
                    {
                        "cohort": group,
                        "id": case["id"],
                        "method": method,
                        "tool": extra,
                        "citations": [r["citation"] for r in rows],
                        "requiredClaims": len(required),
                        "completeClaims": sorted(k for k, v in required.items() if v <= seen),
                        "allListed": bool(required) and all(v <= seen for v in required.values()),
                        "originalLines": len(seen),
                        "mcpPayloadBytes": sum(len(encoded(p).encode()) for p in packets),
                        "localMs": round(time_ms, 3),
                    }
                )
    engine.library.db.close()
    if engine.grid:
        engine.grid.db.close()
    return {
        "library": name,
        "coldMs": round(cold_ms, 2),
        "documents": len({r.document.name for r in engine.library.sections.values()}),
        "rows": out,
    }


def summarize(sub):
    return {
        "questions": len(sub),
        "positiveQuestions": sum(bool(r["requiredClaims"]) for r in sub),
        "allListedOnPositive": sum(r["allListed"] for r in sub),
        "positiveClaims": sum(r["requiredClaims"] for r in sub),
        "allListedForClaim": sum(len(r["completeClaims"]) for r in sub),
        "secondTools": dict(Counter(r["tool"] for r in sub if r["tool"])),
        "medianPayloadBytes": median(r["mcpPayloadBytes"] for r in sub),
        "medianLocalMs": round(median(r["localMs"] for r in sub), 3),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mixed", type=Path, required=True)
    p.add_argument("--complete-office", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    grouped = []
    for cohort in COHORTS:
        grouped.append(measure("sample", LIB / cohort, [cohort]))
        gc.collect()
    grouped.append(measure("full-office", a.complete_office, ["native-travel", "zip-collisions"]))
    gc.collect()
    grouped.append(measure("mixed", a.mixed, list(COHORTS)))
    summaries = defaultdict(dict)
    for batch in grouped:
        for group, method in sorted({(r["cohort"], r["method"]) for r in batch["rows"]}):
            sub = [r for r in batch["rows"] if (r["cohort"], r["method"]) == (group, method)]
            summaries[batch["library"]].setdefault(group, {})[method] = summarize(sub)
    output = {
        "implementation": sha(Path(__file__).read_bytes()),
        "mixedManifestSHA256": sha((a.mixed / "provenance/library.json").read_bytes()),
        "goldAndQuestionManifests": {g: sha((LIB / g / "evaluation/manifest.json").read_bytes()) for g in COHORTS},
        "method": (
            "Whether every author-listed span for a claim is available. Other passages can also support an answer. "
            "No model judgments or calls. Full native files use verified physical row alignment. "
            "Timings are warm single-run descriptive measurements."
        ),
        "summaries": summaries,
        "runs": grouped,
        "azureSpendUSD": 0,
        "modelCalls": 0,
    }
    write(a.output, output)
    print(
        {
            name: {g: {m: r["allListedOnPositive"] for m, r in methods.items()} for g, methods in groups.items()}
            for name, groups in summaries.items()
        }
    )


if __name__ == "__main__":
    main()
