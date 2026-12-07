"""Measure actual native navigation and exact-row recovery in four complete historical GSA workbooks."""

import argparse
import itertools
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_cell_receipts import install_gate
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes, verify_trace
from run_pilot import REPO, check_source_values
from run_source_context import MODELS
from score_pilot import TOKENIZER, verification_receipts
from worksheet_quota_gate import require_room

from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.section_discovery import load_sections
from fli_demo.tabular_library_mcp import TabularServer

sys.path.insert(0, str(REPO / "scripts"))
import native_library_session as client  # noqa: E402

HERE = Path(__file__).resolve().parent
STUDY = REPO / "demo/source_context"
PANEL = STUDY / "public_rates/edition_transfer/evaluation"
MODES = ("passages", "library", "tabular")
FIXED = REPO / "records/local-context-edition-transfer-20261203.json"


def backend(corpus, mode):
    return TabularServer(corpus, mode, 4) if mode == "tabular" else IndexedServer(corpus, mode, 4)


def schedule(ids):
    rng = random.Random(160123)
    head = ["E06", "E09", "E10"]
    rest = sorted(set(ids) - set(head))
    rng.shuffle(rest)
    order = head + rest
    blocks = []
    for i in range(0, len(order), 4):
        group = list(itertools.product(order[i : i + 4], MODELS, MODES))
        rng.shuffle(group)
        blocks.append(group)
    return blocks


def preflight(a, tool_schemas=None):
    manifest = load(PANEL / "manifest.json")
    assert (a.library / "evaluation/manifest.json").read_bytes() == (PANEL / "manifest.json").read_bytes()
    for key in ("gold", "questions"):
        basename = key + ".json"
        assert (a.library / "evaluation" / basename).read_bytes() == (PANEL / basename).read_bytes()
        assert digest((PANEL / basename).read_bytes()) == manifest[key + "SHA256"]
    corpus = a.library / "corpus"
    assert {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")} == manifest["documents"]
    native = load(a.library / "provenance/library.json")
    for n, s in native["snapshots"].items():
        assert s["sha256"] == manifest["documents"][n] and s["selectedRows"] == s["availableRows"]
        assert digest((a.library / "provenance" / s["map"]).read_bytes()) == s["mapSHA256"]
        assert native["originals"][s["source"]]["sha256"] == manifest["originals"][s["source"]]["sha256"]
    previous = load(FIXED)
    assert previous["freeze"]["manifest"] == manifest
    files = [p for p in previous["freeze"]["implementation"] if p.endswith(".py")]
    files += [
        "scripts/native_library_session.py",
        "scripts/ask_section_library.py",
        "demo/source_context/native-historical-gsa-protocol.md",
        str(Path(__file__).relative_to(REPO)),
    ]
    files += [
        "demo/section_discovery/evaluation/" + x + ".py"
        for x in (
            "run_native_cell_receipts",
            "run_native_depth",
            "run_native_context",
            "worksheet_quota_gate",
            "score_pilot",
            "contiguous_review",
            "run_source_context",
            "run_pilot",
            "quota_cli",
        )
    ]
    files += [
        "src/fli_demo/" + x + ".py"
        for x in (
            "indexed_library_mcp",
            "file_library_mcp",
            "tabular_library_mcp",
            "flat_tabular_rows",
            "table_search",
            "table_lookup",
            "table_lookup_mcp",
            "section_discovery",
            "section_mcp",
            "source_context",
            "source_context_dates",
            "governing_context",
            "publisher_metadata",
        )
    ]
    if tool_schemas is None:
        tool_schemas = {mode: backend(corpus, mode).tool_list() for mode in MODES}
    assert [t["name"] for t in tool_schemas["passages"]] == ["search_passages"]
    assert tool_schemas["library"] == tool_schemas["tabular"]
    assert {s["name"] for s in tool_schemas["library"]} == {
        "search_passages",
        "lookup_rows",
        "open_section",
        "inspect_context",
    }
    return {
        "manifest": manifest,
        "implementation": {k: digest((REPO / k).read_bytes()) for k in sorted(set(files))},
        "originalsAndMaps": native,
        "prompt": client.TEMPLATE,
        "models": list(MODELS),
        "modes": list(MODES),
        "toolSchemas": tool_schemas,
        "judge": "gpt-6.2-sol",
        "maxSuccessfulCalls": 4,
        "repeats": 1,
        "blocks": [[list(j) for j in b] for b in schedule([q["id"] for q in load(PANEL / "questions.json")])],
        "fixedPacketPrimarySHA256": digest(FIXED.read_bytes()),
        "lastAllowed": a.until.isoformat(),
        "maxMeter": 70,
    }


def targets(q):
    return {
        (e["file"], n)
        for fact in q["claims"]
        if not fact.get("abstention")
        for e in fact["evidence"]
        for n in range(e["start"], e["end"] + 1)
    }


class Replay:
    """Reuse one local reader per mode. Session history and allowance are isolated inside the replay lock."""

    def __init__(self, corpus):
        self.corpus = corpus
        self.servers = {}
        self.lock = threading.Lock()

    def run(self, mode, q, events, native):
        with self.lock:
            if mode not in self.servers:
                self.servers[mode] = backend(self.corpus, mode)
            server = self.servers[mode]
            server.remaining = 4
            server.history.clear()
            goal = targets(q)
            accumulated = set()
            sources = []
            actions = []
            for c in events:
                tool, args = c["tool"], c["arguments"]
                action = {"tool": tool, "arguments": args}
                pkt = evidence(c) if native else None
                try:
                    result = server.call(tool, args)
                except (ValueError, KeyError) as exc:
                    assert pkt is None
                    action["localRejection"] = str(exc)
                else:
                    missing = (pkt is None) if native else "packetSHA256" not in c
                    if missing:
                        action["nativeError"] = True
                    else:
                        if native:
                            assert pkt == result
                        check_source_values(result["sources"], self.corpus)
                        data = encode(result)
                        coords = {
                            (s["document"], n)
                            for s in result["sources"]
                            for n in range(s["start_line"], s["end_line"] + 1)
                        }
                        unseen = (goal & coords) - accumulated
                        accumulated |= coords
                        action.update(
                            sources=[s["citation"] for s in result["sources"]],
                            packetSHA256=digest(data.encode()),
                            packetBytes=len(data.encode()),
                            visiblePacketTokens=len(TOKENIZER.encode(data, disallowed_special=())),
                            newTargetRows=[f"{d}:L{n}-L{n}" for d, n in sorted(unseen)],
                            targetEvidenceComplete=bool(goal) and goal <= accumulated,
                        )
                        if "indexedRows" in result:
                            action["indexedRows"] = result["indexedRows"]
                        if "match" in result:
                            action["exactMatch"] = {
                                k: v
                                for k, v in result["match"].items()
                                if k
                                in (
                                    "field",
                                    "value",
                                    "matchedRows",
                                    "fiscalYear",
                                    "rows",
                                    "matchesWithoutVerifiedFiscalYear",
                                )
                            }
                        sources += result["sources"]
                if native:
                    action["nativeStatus"] = c["status"]
                else:
                    assert action == {k: v for k, v in c.items() if k != "nativeStatus"}
                actions.append(action)
            assert sum("packetSHA256" in v for v in actions) <= 4
            return sources, actions


def directory(a, j):
    q, model, mode = j
    return a.work / "sessions" / model / mode / q


def summary(rows):
    out = {}
    for model, mode in itertools.product(MODELS, MODES):
        group = [r for r in rows if (r["model"], r["config"]) == (model, mode)]
        total = Counter()
        for r in group:
            total.update(r["usage"])
        out.setdefault(model, {})[mode] = {
            "n": len(group),
            "pass": sum(r["pass"] for r in group),
            "facts": sum(bool(r["grade"]["claims"]) and all(c["correct"] for c in r["grade"]["claims"]) for r in group),
            "materialExtras": sum(r["grade"]["materialExtra"] for r in group),
            "medianSeconds": median(r["elapsedSeconds"] for r in group) if group else None,
            "usage": dict(total),
            "verbatimOpening": sum(r["openingVerbatim"] for r in group),
            "usedExactLookup": sum(
                any(c["tool"] == "lookup_rows" and "packetSHA256" in c for c in r["calls"]) for r in group
            ),
            "completeTargetEvidence": sum(any(c.get("targetEvidenceComplete") for c in r["calls"]) for r in group),
            "toolCalls": dict(Counter(c["tool"] for r in group for c in r["calls"])),
            "packetBytes": sum(c.get("packetBytes", 0) for r in group for c in r["calls"]),
        }
    return out


def followup(a, j, q, resources, sections, do_grade):
    key, model, mode = j
    f = directory(a, j)
    t = verify_trace(f, q["question"], mode, model, client.TEMPLATE)
    sources, actions = resources.run(mode, q, t["calls"], True)
    gpath = f / "grade.json"
    if do_grade and not gpath.is_file():
        require_room(a)
        g = review_union(
            q,
            normalize_citation_dashes(t["answer"]),
            sources,
            a.library / "corpus",
            f / "judges",
            a.quota_state,
            a.until,
            sections,
        )
        save(gpath, g)
    g = load(gpath)
    return {
        "id": key,
        "sourceId": key,
        "model": model,
        "config": mode,
        "repeat": 1,
        "question": q["question"],
        "answer": t["answer"],
        "pass": bool(t["attemptStatus"] == "completed" and sources and not t["citationIssue"] and g["pass"]),
        "grade": g["grade"],
        "review": {k: v for k, v in g.items() if k != "grade"},
        "calls": actions,
        "usage": t["usage"],
        "elapsedSeconds": t["elapsedSeconds"],
        "eventsSHA256": t["eventsSHA256"],
        "promptSHA256": t["promptSHA256"],
        "nativeCitationIssue": t["citationIssue"],
        "attemptStatus": t["attemptStatus"],
        "sessionSHA256": digest(t["session"].encode()) if t["session"] else None,
        "openingVerbatim": bool(
            actions and actions[0]["tool"] == "search_passages" and actions[0]["arguments"] == {"query": q["question"]}
        ),
    }


def portable(a, record):
    assert record["freeze"] == preflight(a)
    assert record["byModel"] == summary(record["trials"])
    gold = {q["id"]: q for q in load(PANEL / "gold.json")}
    replay = Replay(a.library / "corpus")
    plan = [tuple(j) for b in record["freeze"]["blocks"] for j in b]
    observed = [(t["id"], t["model"], t["config"]) for t in record["trials"]]
    assert observed == [j for j in plan if j in observed]
    n = 0
    sessions = set()
    for t in record["trials"]:
        q = gold[t["id"]]
        assert t["question"] == q["question"] and t["promptSHA256"] == digest(
            (client.TEMPLATE + q["question"]).encode()
        )
        if t["sessionSHA256"]:
            assert t["sessionSHA256"] not in sessions
            sessions.add(t["sessionSHA256"])
        _, calls = replay.run(t["config"], q, t["calls"], False)
        n += sum("packetSHA256" in c for c in calls)
    return n


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for k in ("library", "work", "output", "quota-state"):
        p.add_argument("--" + k, required=True, type=Path)
    p.add_argument("--until", required=True, type=datetime.fromisoformat)
    p.add_argument("--workers", type=int, default=5)
    a = p.parse_args()
    assert a.until.tzinfo and 1 <= a.workers <= 8 and not a.work.resolve().is_relative_to(REPO)
    if a.stage == "replay":
        record = load(a.output)
        assert portable(a, record) == record["verifiedOriginalPackets"]
        print("Verified packets:", record["verifiedOriginalPackets"])
        return
    f = a.work / "freeze.json"
    want = preflight(a)
    if a.stage == "freeze" and not f.is_file():
        save(f, want)
    assert load(f) == want
    if a.stage == "freeze":
        return
    gold = {q["id"]: q for q in load(PANEL / "gold.json")}
    blocks = [[tuple(j) for j in b] for b in want["blocks"]]
    corpus = a.library / "corpus"
    sections = {s.reference: s for s in load_sections(corpus)}
    readers = Replay(corpus)

    def capture(j):
        key, model, mode = j
        root = directory(a, j)
        if not (root / "trace.json").exists():
            require_room(a)
            mod = "fli_demo.tabular_library_mcp" if mode == "tabular" else "fli_demo.indexed_library_mcp"
            client.run(corpus, mode, model, gold[key]["question"], root, module=mod, modes=MODES)
        print("captured", *j, flush=True)

    if a.stage == "all":
        install_gate(a)
        check_login()
        require_room(a, True)
        with ThreadPoolExecutor(a.workers) as pool:
            for block in blocks:
                list(pool.map(capture, block))
                list(pool.map(lambda j: followup(a, j, gold[j[0]], readers, sections, True), block))
                print("reviewed block", sorted({j[0] for j in block}), flush=True)
        require_room(a, True)
        return
    jobs = [j for block in blocks for j in block]
    complete = [j for j in jobs if (directory(a, j) / "grade.json").is_file()]
    rows = [followup(a, j, gold[j[0]], readers, sections, False) for j in complete]
    check = verification_receipts(a.work / "sessions")
    linked = 0
    for r, j in zip(rows, complete, strict=True):
        available = [load(z) for z in (directory(a, j) / "judges").rglob("receipt.json")]
        for used in r["review"]["receipts"]:
            assert sum(all(k in receipt and receipt[k] == v for k, v in used.items()) for receipt in available) == 1
            linked += 1
    out = {
        "study": "Native multi-tool historical GSA transfer, previously consumed questions",
        "freeze": want,
        "trials": rows,
        "byModel": summary(rows),
        "unclosedJobs": [list(j) for j in jobs if j not in complete],
        "capturedFirstAttempts": [list(j) for j in jobs if (directory(a, j) / "trace.json").is_file()],
        "verifiedBlindJudgeReceipts": {**check, "linkedVerdicts": linked},
        "azureSpendUSD": 0,
    }
    out["verifiedOriginalPackets"] = portable(a, out)
    save(a.output, out)
    print(encode(out["byModel"]))


if __name__ == "__main__":
    main()
