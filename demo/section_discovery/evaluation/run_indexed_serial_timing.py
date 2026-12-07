"""Sequential, counterbalanced native timing over four predetermined primary cases."""

import argparse
import itertools
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from contiguous_review import review_union
from quota_cli import digest, encode, load, save
from run_indexed_mixture import COHORTS, MODES, REPO, client
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes, verify_trace
from run_pilot import check_source_values
from run_source_context import ContextPilot

from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.section_discovery import load_sections

UNTIL = datetime.fromisoformat("2026-12-03T22:42:00+00:00")
PRIMARY = "29d0cc00ea3103cf6ee2917d6fd746b05c4cb86c21aaaf7154e89335b9033bd9"
SALT = "native-serial-timing-20261203|"
SURFACES = ("library", "indexed")
PROTOCOL = REPO / "demo/source_context/indexed-serial-timing-protocol.md"


def now():
    return datetime.now(UTC)


def seal(args):
    f = load(args.primary_freeze)
    assert digest(args.primary_freeze.read_bytes()) == PRIMARY
    assert all(digest((REPO / name).read_bytes()) == sha for name, sha in f["implementation"].items())
    assert set(SURFACES) <= set(f["modes"]) and f["prompt"] == client.TEMPLATE
    categories = {}
    key_cases = {}
    for group, folder in COHORTS.items():
        m = load(folder / "manifest.json")
        assert f["studies"][group] == digest((folder / "manifest.json").read_bytes())
        assert digest((folder / "gold.json").read_bytes()) == m["goldSHA256"]
        for c in load(folder / "gold.json"):
            key = group + "_" + c["id"]
            if key not in f["selection"]:
                continue
            cat = ("GSA absence" if c["unanswerable"] else "GSA positive") if group == "gsa-new" else group
            categories.setdefault(cat, []).append(key)
            key_cases[key] = c
    picked = {c: min(ks, key=lambda k: digest((SALT + k).encode())) for c, ks in sorted(categories.items())}
    assert set(picked.values()) == {"gsa-new_F01", "gsa-new_F08", "census-holdout_CH09", "mixed_M10"}
    blocks = sorted(itertools.product(picked.values(), f["models"]), key=lambda b: digest(encode([SALT, *b]).encode()))
    jobs = []
    for rep in (1, 2):
        for i in range(len(blocks)) if rep == 1 else reversed(range(len(blocks))):
            key, model = blocks[i]
            surfaces = SURFACES if (i + rep - 1) % 2 == 0 else SURFACES[::-1]
            for pos, mode in enumerate(surfaces, 1):
                jobs.append({"id": key, "model": model, "repeat": rep, "position": pos, "mode": mode})
    assert len(jobs) == 32 and all(
        Counter((j["mode"], j["position"]) for j in jobs)[s, p] == 8 for s in SURFACES for p in (1, 2)
    )
    assert digest((args.library / "provenance/library.json").read_bytes()) == f["manifestSHA256"]
    manifest = load(args.library / "provenance/library.json")
    for name, h in f["documents"].items():
        assert digest((args.library / "corpus" / name).read_bytes()) == h
        spec = manifest["snapshots"][name]
        if spec.get("map") and spec.get("mapSHA256"):
            assert digest((args.library / "provenance" / spec["map"]).read_bytes()) == spec["mapSHA256"]
    assert len(f["documents"]) == 54
    spec = {
        "schema": "fli.indexed-serial-timing.v1",
        "primaryFreezeSHA256": PRIMARY,
        "protocolSHA256": digest(PROTOCOL.read_bytes()),
        "runnerSHA256": digest(Path(__file__).read_bytes()),
        "cutoff": UNTIL.isoformat(),
        "categories": {k: sorted(v) for k, v in categories.items()},
        "selected": picked,
        "salt": SALT,
        "models": f["models"],
        "cases": {k: f["selection"][k] for k in picked.values()},
        "order": jobs,
    }
    return spec, {k: key_cases[k] for k in picked.values()}


def folder(args, n):
    return args.work / "sessions" / f"{n + 1:02}"


def wait_primary(args, spec):
    while not args.primary_result.is_file():
        if now() + timedelta(minutes=12) >= UNTIL:
            return False
        time.sleep(10)
    result = load(args.primary_result)
    assert result["freeze"] == load(args.primary_freeze) and len(result["trials"]) == 72
    return True


def answer(args, spec, cases):
    if not wait_primary(args, spec):
        return "primary publication missed the remaining answering window"
    gate = SimpleNamespace(until=UNTIL, quota_state=args.quota_state)
    for n, j in enumerate(spec["order"]):
        base = folder(args, n)
        done = base / "clock.json"
        if done.exists():
            continue
        if (base / "prompt.txt").exists():
            return "unclosed first attempt in position " + str(n + 1)
        try:
            ContextPilot.guard(gate)
        except RuntimeError as err:
            return str(err)
        began = now()
        tr = client.run(
            args.library / "corpus",
            j["mode"],
            j["model"],
            cases[j["id"]]["question"],
            base,
            module="fli_demo.indexed_library_mcp",
            modes=MODES,
        )
        ended = now()
        assert ended <= UNTIL
        save(
            done,
            {"startUTC": began.isoformat(), "endUTC": ended.isoformat(), "elapsedNativeSeconds": tr["elapsedSeconds"]},
        )
        print(
            "serial",
            n + 1,
            "of",
            len(spec["order"]),
            j["model"],
            j["mode"],
            tr["attemptStatus"],
            tr["elapsedSeconds"],
            flush=True,
        )
    return None


def summary(rows):
    out = {}
    for model in sorted({r["model"] for r in rows}):
        by = {}
        for mode in SURFACES:
            sub = [r for r in rows if r["model"] == model and r["mode"] == mode]
            done = [r for r in sub if r["status"] == "completed"]
            usage = Counter()
            for r in done:
                usage.update(r["usage"])
            by[mode] = {
                "attempted": len(sub),
                "completed": len(done),
                "graded": sum(r["fullySupported"] is not None for r in sub),
                "fullySupported": sum(r["fullySupported"] is True for r in sub),
                "facts": sum(r["facts"] is True for r in sub),
                "medianSeconds": statistics.median(r["elapsedSeconds"] for r in done) if done else None,
                "usage": dict(usage),
            }
        out[model] = by
    groups = {}
    for r in rows:
        groups.setdefault((r["id"], r["model"], r["repeat"]), {})[r["mode"]] = r
    pairs = []
    for (key, model, rep), group in sorted(groups.items()):
        if len(group) != 2 or any(r["status"] != "completed" for r in group.values()):
            continue
        a, b = (group[k] for k in SURFACES)
        pairs.append(
            {
                "id": key,
                "model": model,
                "repeat": rep,
                "firstMode": a["mode"] if a["position"] == 1 else b["mode"],
                "secondsIndexedMinusLibrary": round(b["elapsedSeconds"] - a["elapsedSeconds"], 3),
                "inputIndexedMinusLibrary": b["usage"]["input_tokens"] - a["usage"]["input_tokens"],
                "cachedInputIndexedMinusLibrary": b["usage"].get("cached_input_tokens", 0)
                - a["usage"].get("cached_input_tokens", 0),
                "supportedLibraryIndexed": [a["fullySupported"], b["fullySupported"]],
            }
        )
    return out, pairs


def grade_and_replay(args, spec, cases, grade):
    corpus = args.library / "corpus"
    sections = {s.reference: s for s in load_sections(corpus)}
    ranks = [n for n in range(len(spec["order"])) if (folder(args, n) / "clock.json").exists()]
    # All local replay timings precede blind grading and use one local replay worker and a warm reader per mode.
    readers, buildup = {}, {}
    for mode in SURFACES:
        t = time.perf_counter_ns()
        readers[mode] = IndexedServer(corpus, mode, 4)
        buildup[mode] = round((time.perf_counter_ns() - t) / 1e6, 3)
    prepared = {}
    rows = []
    last = None
    for n in ranks:
        j = spec["order"][n]
        source = folder(args, n)
        q = cases[j["id"]]
        clock = load(source / "clock.json")
        start, end = (datetime.fromisoformat(clock[k]) for k in ("startUTC", "endUTC"))
        assert (not last or last <= start) and start <= end <= UNTIL
        last = end
        tr = verify_trace(source, q["question"], j["mode"], j["model"], client.TEMPLATE)
        assert clock["elapsedNativeSeconds"] == tr["elapsedSeconds"]
        reader = readers[j["mode"]]
        reader.history.clear()
        reader.remaining = 4
        orig, actions = [], []
        for c in tr["calls"]:
            packet = evidence(c)
            t = time.perf_counter_ns()
            try:
                rebuilt = reader.call(c["tool"], c["arguments"])
            except ValueError as err:
                assert packet is None
                actions.append({"tool": c["tool"], "arguments": c["arguments"], "localRejection": str(err)})
                continue
            elapsed = round((time.perf_counter_ns() - t) / 1e6, 3)
            if packet is None:
                actions.append({"tool": c["tool"], "arguments": c["arguments"], "nativeError": True})
                continue
            assert rebuilt == packet
            check_source_values(packet["sources"], corpus)
            actions.append(
                {
                    "tool": c["tool"],
                    "arguments": c["arguments"],
                    "packetSHA256": digest(encode(packet).encode()),
                    "sources": [r["citation"] for r in packet["sources"]],
                    "bytes": len(encode(packet).encode()),
                    "separateWarmLocalReplayMs": elapsed,
                }
            )
            orig.extend(packet["sources"])
        prepared[n] = (q, tr, orig, source)
        rows.append(
            {
                **j,
                **clock,
                "positionInRun": n + 1,
                "status": tr["attemptStatus"],
                "citationIssue": tr["citationIssue"],
                "elapsedSeconds": tr["elapsedSeconds"],
                "usage": tr["usage"],
                "answer": tr["answer"],
                "calls": actions,
                "sessionSHA256": digest(tr["session"].encode()) if tr["session"] else None,
                "eventsSHA256": tr["eventsSHA256"],
                "promptSHA256": tr["promptSHA256"],
            }
        )

    def review(n):
        q, tr, orig, source = prepared[n]
        target = source / "grade.json"
        if target.exists():
            return
        if grade and tr["attemptStatus"] == "completed" and now() + timedelta(minutes=12) < UNTIL:
            try:
                value = review_union(
                    q,
                    normalize_citation_dashes(tr["answer"]),
                    orig,
                    corpus,
                    source / "blind-review",
                    args.quota_state,
                    UNTIL,
                    sections,
                )
            except RuntimeError as err:
                save(source / "grade-stop.json", {"reason": str(err)})
                return
            save(target, value)

    if grade:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(review, ranks))
    for n, row in zip(ranks, rows, strict=True):
        doc = folder(args, n) / "grade.json"
        g = load(doc) if doc.exists() else None
        row["fullySupported"] = bool(g["pass"] and prepared[n][2] and not row["citationIssue"]) if g else None
        row["facts"] = all(c["correct"] for c in g["grade"]["claims"]) if g else None
        row["grade"] = g
    assert len({r["sessionSHA256"] for r in rows if r["sessionSHA256"]}) == sum(bool(r["sessionSHA256"]) for r in rows)
    by, pairs = summary(rows)
    return {
        "freeze": spec,
        "sessions": rows,
        "completedPairs": pairs,
        "byModel": by,
        "localIndexBuildMs": buildup,
        "planned": 32,
        "attemptedClosed": len(rows),
        "completed": sum(r["status"] == "completed" for r in rows),
        "graded": sum(r["fullySupported"] is not None for r in rows),
        "azureRequests": 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "replay"))
    for arg in ("library", "work", "quota-state", "primary-freeze", "primary-result", "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    args = p.parse_args()
    assert not args.work.resolve().is_relative_to(REPO)
    spec, cases = seal(args)
    path = args.work / "freeze.json"
    if args.stage == "freeze" and not path.exists():
        save(path, spec)
    assert load(path) == spec
    if args.stage == "freeze":
        print(spec["selected"])
        return
    reason = None
    if args.stage == "all":
        reason = answer(args, spec, cases)
        save(args.work / "answer-phase.json", {"stopped": reason, "closedAtUTC": now().isoformat()})
    report = grade_and_replay(args, spec, cases, grade=args.stage == "all")
    report["answerPhase"] = load(args.work / "answer-phase.json")
    if args.stage == "all":
        save(args.output, report)
    else:
        prev = load(args.output)
        for d in [prev, report]:
            del d["localIndexBuildMs"]
            for r in d["sessions"]:
                for c in r["calls"]:
                    c.pop("separateWarmLocalReplayMs", None)
        assert report == prev
    print({k: report[k] for k in ("planned", "attemptedClosed", "completed", "graded")}, flush=True)


if __name__ == "__main__":
    main()
