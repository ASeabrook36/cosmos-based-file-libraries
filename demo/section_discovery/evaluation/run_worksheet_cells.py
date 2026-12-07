"""Evaluate a source-bound worksheet cell tool against matched row and passage interfaces."""

import argparse
import itertools
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes, verify_trace
from run_pilot import REPO, check_source_values
from run_source_context import MODELS, ContextPilot

from fli_demo.section_discovery import load_sections
from fli_demo.worksheet_cells_mcp import MODES, CellServer

sys.path.insert(0, str(REPO / "scripts"))
import native_library_session as client  # noqa: E402

STUDY = REPO / "demo/source_context"
CORPUS = STUDY / "libraries/census/corpus"
PANEL = STUDY / "public_census/holdout/evaluation"


def code_seal():
    files = [
        Path(__file__),
        STUDY / "worksheet-cell-protocol.md",
        REPO / "scripts/native_library_session.py",
        REPO / "scripts/ask_section_library.py",
    ]
    files.extend(
        REPO / "src/fli_demo" / (name + ".py")
        for name in (
            "worksheet_cells_mcp",
            "worksheet_grid",
            "worksheet_grid_mcp",
            "section_mcp",
            "section_discovery",
            "source_context_mcp",
        )
    )
    files.extend(
        Path(__file__).with_name(name + ".py")
        for name in (
            "quota_cli",
            "run_source_context",
            "run_native_depth",
            "run_native_context",
            "contiguous_review",
            "run_pilot",
        )
    )
    files.extend((CORPUS.parent / "provenance").glob("*.grid.json"))
    return {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in files}


def validate_calls(trace, mode):
    server = CellServer(CORPUS, mode, 4)
    originals, actions = [], []
    for c in trace["calls"]:
        packet = evidence(c)
        action = {"tool": c["tool"], "arguments": c["arguments"]}
        try:
            local = server.call(c["tool"], c["arguments"])
        except ValueError as err:
            assert packet is None
            action["localRejection"] = str(err)
        else:
            if packet is None:
                action["nativeError"] = True
            else:
                assert local == packet
                check_source_values(packet["sources"], CORPUS)
                originals.extend(packet["sources"])
                action.update(
                    sources=[r["citation"] for r in packet["sources"]],
                    packetSHA256=digest(encode(packet).encode()),
                    packetBytes=len(encode(packet).encode()),
                )
                if "cells" in packet:
                    action.update(
                        cells=packet["cells"],
                        matchingRows=packet["matchingRows"],
                        matchingCells=packet["matchingCells"],
                    )
        actions.append(action)
    return originals, actions


def summary(rows):
    output = {}
    for model, mode in itertools.product(MODELS, MODES):
        subset = [r for r in rows if (r["model"], r["config"]) == (model, mode)]
        usage = Counter()
        for r in subset:
            usage.update(r["usage"])
        output.setdefault(model, {})[mode] = {
            "n": len(subset),
            "pass": sum(r["pass"] for r in subset),
            "facts": sum(all(c["correct"] for c in r["grade"]["claims"]) for r in subset),
            "medianSeconds": median(r["elapsedSeconds"] for r in subset),
            "usage": dict(usage),
            "openingVerbatim": sum(r["openingVerbatim"] for r in subset),
            "sessionsUsing": {
                name: sum(any(c["tool"] == name and "packetSHA256" in c for c in r["calls"]) for r in subset)
                for name in ("search_passages", "search_worksheet", "read_worksheet_cells")
            },
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["code", "freeze", "all", "publish", "replay"])
    for key in ("work", "output", "quota-state"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--until", type=datetime.fromisoformat, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    assert not args.work.resolve().is_relative_to(REPO) and args.until.tzinfo
    args.work.mkdir(parents=True, exist_ok=True)
    code = code_seal()
    code_path = args.work / "reader.json"
    if args.stage == "code" and not code_path.exists():
        save(code_path, code)
    assert code == load(code_path)
    if args.stage == "code":
        return
    gold = load(PANEL / "gold.json")
    manifest = load(PANEL / "manifest.json")
    assert manifest["documents"] == {p.name: digest(p.read_bytes()) for p in CORPUS.glob("*.md")}
    assert manifest["goldSHA256"] == digest((PANEL / "gold.json").read_bytes()) and manifest[
        "questionsSHA256"
    ] == digest((PANEL / "questions.json").read_bytes())
    assert [(r["id"], r["question"]) for r in gold] == [
        (r["id"], r["question"]) for r in load(PANEL / "questions.json")
    ]
    by_id = {r["id"]: r for r in gold}
    assert len(by_id) == len(gold)
    seal = {
        "manifest": manifest,
        "implementation": code,
        "models": list(MODELS),
        "methods": list(MODES),
        "prompt": client.TEMPLATE,
        "maxSuccessfulCalls": 4,
        "lastAllowed": args.until.isoformat(),
    }
    if args.stage == "freeze" and not (args.work / "freeze.json").exists():
        save(args.work / "freeze.json", seal)
    assert seal == load(args.work / "freeze.json")
    if args.stage == "freeze":
        return
    jobs = list(itertools.product(by_id, MODELS, MODES))
    random.Random(390347).shuffle(jobs)
    sections = {s.reference: s for s in load_sections(CORPUS)}

    def where(job):
        key, model, mode = job
        return args.work / "sessions" / model / mode / key

    def ask(job):
        key, model, mode = job
        folder = where(job)
        if not (folder / "trace.json").exists():
            ContextPilot.guard(SimpleNamespace(until=args.until, quota_state=args.quota_state))
            client.run(
                CORPUS, mode, model, by_id[key]["question"], folder, module="fli_demo.worksheet_cells_mcp", modes=MODES
            )

    def inspect(job):
        key, model, mode = job
        q = by_id[key]
        folder = where(job)
        t = verify_trace(folder, q["question"], mode, model, client.TEMPLATE)
        originals, calls = validate_calls(t, mode)
        grade_path = folder / "grade.json"
        if args.stage == "all" and not grade_path.exists():
            result = review_union(
                q,
                normalize_citation_dashes(t["answer"]),
                originals,
                CORPUS,
                folder / "judges",
                args.quota_state,
                args.until,
                sections,
            )
            save(grade_path, result)
        g = load(grade_path)
        return {
            "id": key,
            "question": q["question"],
            "model": model,
            "config": mode,
            "repeat": 1,
            "answer": t["answer"],
            "pass": bool(g["pass"] and originals and t["attemptStatus"] == "completed" and not t["citationIssue"]),
            "grade": g["grade"],
            "review": {k: v for k, v in g.items() if k != "grade"},
            "nativeCitationIssue": t["citationIssue"],
            "calls": calls,
            "usage": t["usage"],
            "elapsedSeconds": t["elapsedSeconds"],
            "eventsSHA256": t["eventsSHA256"],
            "openingVerbatim": bool(
                calls and calls[0]["tool"] == "search_passages" and calls[0]["arguments"] == {"query": q["question"]}
            ),
        }

    if args.stage == "all":
        check_login()
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(ask, jobs))
            list(pool.map(inspect, jobs))
        return
    rows = [inspect(j) for j in jobs]
    result = {"freeze": seal, "trials": rows, "byModel": summary(rows), "azureSpendUSD": 0}
    if args.stage == "publish":
        save(args.output, result)
    else:
        assert result == load(args.output)
    print(encode(result["byModel"]))


if __name__ == "__main__":
    main()
