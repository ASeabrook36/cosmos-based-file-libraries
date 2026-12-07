"""Run matching native sessions with manual or automatic access to source-owned workbook rows."""

import argparse
import hashlib
import itertools
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes, verify_trace
from run_pilot import REPO, check_source_values
from run_source_context import MODELS, ContextPilot

from fli_demo.section_discovery import load_sections

sys.path.insert(0, str(REPO / "scripts"))
import native_library_session as client  # noqa: E402

STUDY = REPO / "demo/source_context"
MODES = ("passages", "library", "indexed")
COHORTS = {
    "gsa-new": STUDY / "public_rates/full_file_holdout/evaluation",
    "census-holdout": STUDY / "public_census/holdout/evaluation",
    "mixed": STUDY / "libraries/mixed/evaluation",
}


def select():
    result = {}

    def order(q):
        return hashlib.sha256(("indexed-composition-1203|" + q["id"]).encode()).digest()

    for group, folder in COHORTS.items():
        cases = load(folder / "gold.json")
        manifest = load(folder / "manifest.json")
        assert digest((folder / "questions.json").read_bytes()) == manifest["questionsSHA256"]
        assert digest((folder / "gold.json").read_bytes()) == manifest["goldSHA256"]
        if group == "census-holdout":
            cases = sorted((q for q in cases if not q["unanswerable"]), key=order)[:2]
        if group == "mixed":
            cases = [
                min((q for q in cases if q["category"] == category), key=order)
                for category in ("scope_exception", "version_clock")
            ]
        for q in cases:
            result[group + "_" + q["id"]] = (group, q)
    assert len(result) == 12
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", "all", "publish", "replay"])
    for key in ("library", "work", "quota-state", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--until", required=True, type=datetime.fromisoformat)
    parser.add_argument("--workers", default=4, type=int)
    args = parser.parse_args()
    assert args.until.tzinfo is not None and not args.work.resolve().is_relative_to(REPO)
    from fli_demo.indexed_library_mcp import IndexedServer

    selected = select()
    corpus = args.library / "corpus"
    manifest_file = args.library / "provenance/library.json"
    expected = {k: v["sha256"] for k, v in load(manifest_file)["snapshots"].items()}
    assert {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")} == expected
    for name, folder in COHORTS.items():
        for doc, version in load(folder / "manifest.json")["documents"].items():
            assert expected[doc] == version, (name, doc)
    files = [
        Path(__file__),
        STUDY / "indexed-search-protocol.md",
        REPO / "scripts/native_library_session.py",
        REPO / "scripts/ask_section_library.py",
    ]
    files.extend(
        Path(__file__).with_name(n + ".py")
        for n in (
            "contiguous_review",
            "run_native_depth",
            "run_native_context",
            "quota_cli",
            "run_pilot",
            "run_source_context",
        )
    )
    files.extend(
        REPO / "src/fli_demo" / (n + ".py")
        for n in (
            "indexed_library_mcp",
            "file_library_mcp",
            "section_discovery",
            "section_mcp",
            "source_context",
            "source_context_dates",
            "governing_context",
            "table_search",
            "table_lookup",
            "publisher_metadata",
            "worksheet_grid",
            "worksheet_grid_mcp",
        )
    )
    seal = {
        "implementation": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files},
        "documents": expected,
        "manifestSHA256": digest(manifest_file.read_bytes()),
        "studies": {k: digest((v / "manifest.json").read_bytes()) for k, v in COHORTS.items()},
        "selection": {k: {"cohort": g, "id": q["id"], "question": q["question"]} for k, (g, q) in selected.items()},
        "prompt": client.TEMPLATE,
        "models": list(MODELS),
        "modes": list(MODES),
        "lastAllowed": args.until.isoformat(),
    }
    freeze = args.work / "freeze.json"
    if args.stage == "freeze" and not freeze.exists():
        save(freeze, seal)
    assert seal == load(freeze)
    if args.stage == "freeze":
        return
    jobs = list(itertools.product(selected, MODELS, MODES))
    random.Random(391136).shuffle(jobs)
    sections = {s.reference: s for s in load_sections(corpus)}
    local = threading.local()

    def where(job):
        key, model, mode = job
        return args.work / "sessions" / model / mode / key

    def ask(job):
        key, model, mode = job
        folder = where(job)
        if not (folder / "trace.json").exists():
            ContextPilot.guard(SimpleNamespace(until=args.until, quota_state=args.quota_state))
            client.run(
                corpus,
                mode,
                model,
                selected[key][1]["question"],
                folder,
                module="fli_demo.indexed_library_mcp",
                modes=MODES,
            )

    def inspect(job):
        key, model, mode = job
        group, q = selected[key]
        folder = where(job)
        t = verify_trace(folder, q["question"], mode, model, client.TEMPLATE)
        readers = getattr(local, "readers", {})
        if mode not in readers:
            readers[mode] = IndexedServer(corpus, mode, 4)
        local.readers = readers
        server = readers[mode]
        server.history.clear()
        server.remaining = 4
        actions, originals = [], []
        for c in t["calls"]:
            pkt = evidence(c)
            a = {"tool": c["tool"], "arguments": c["arguments"]}
            try:
                expected_packet = server.call(c["tool"], c["arguments"])
            except ValueError as err:
                assert pkt is None
                a["localRejection"] = str(err)
            else:
                if pkt is None:
                    a["nativeError"] = True
                else:
                    assert pkt == expected_packet
                    check_source_values(pkt["sources"], corpus)
                    originals.extend(pkt["sources"])
                    a.update(
                        sources=[r["citation"] for r in pkt["sources"]],
                        packetSHA256=digest(encode(pkt).encode()),
                        packetBytes=len(encode(pkt).encode()),
                    )
                    if "indexedRows" in pkt:
                        a["indexedRows"] = pkt["indexedRows"]
            actions.append(a)
        target = folder / "grade.json"
        if args.stage == "all" and not target.exists():
            save(
                target,
                review_union(
                    q,
                    normalize_citation_dashes(t["answer"]),
                    originals,
                    corpus,
                    folder / "judges",
                    args.quota_state,
                    args.until,
                    sections,
                ),
            )
        g = load(target)
        return {
            "id": key,
            "sourceId": q["id"],
            "cohort": group,
            "question": q["question"],
            "model": model,
            "config": mode,
            "repeat": 1,
            "answer": t["answer"],
            "pass": bool(g["pass"] and originals and t["attemptStatus"] == "completed" and not t["citationIssue"]),
            "grade": g["grade"],
            "review": {k: v for k, v in g.items() if k != "grade"},
            "calls": actions,
            "usage": t["usage"],
            "elapsedSeconds": t["elapsedSeconds"],
            "nativeCitationIssue": t["citationIssue"],
            "eventsSHA256": t["eventsSHA256"],
            "openingVerbatim": bool(
                actions
                and actions[0]["tool"] == "search_passages"
                and actions[0]["arguments"] == {"query": q["question"]}
            ),
        }

    if args.stage == "all":
        check_login()
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(ask, jobs))
            list(pool.map(inspect, jobs))
        return
    rows = [inspect(j) for j in jobs]
    from collections import Counter
    from statistics import median

    by = {}
    for model, mode in itertools.product(MODELS, MODES):
        sub = [r for r in rows if r["model"] == model and r["config"] == mode]
        usage = Counter()
        for r in sub:
            usage.update(r["usage"])
        by.setdefault(model, {})[mode] = {
            "n": len(sub),
            "pass": sum(r["pass"] for r in sub),
            "facts": sum(all(c["correct"] for c in r["grade"]["claims"]) for r in sub),
            "usage": dict(usage),
            "medianSeconds": median(r["elapsedSeconds"] for r in sub),
            "indexedOpenings": sum(bool(r["calls"] and "indexedRows" in r["calls"][0]) for r in sub),
            "toolCalls": dict(Counter(c["tool"] for r in sub for c in r["calls"])),
        }
    d = {"freeze": seal, "trials": rows, "byModel": by, "azureSpendUSD": 0}
    if args.stage == "publish":
        save(args.output, d)
    else:
        assert d == load(args.output)
    print(encode(by))


if __name__ == "__main__":
    main()
