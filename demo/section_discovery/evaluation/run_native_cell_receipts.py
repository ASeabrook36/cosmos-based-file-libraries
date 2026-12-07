"""Run or replay the prospective paired smaller-reader Census cell-citation development panel."""

import argparse
import itertools
import os
import random
import shlex
import shutil
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes
from run_pilot import REPO, check_source_values
from run_source_context import JUDGE
from run_worksheet_cells import CORPUS, PANEL, STUDY
from score_pilot import TOKENIZER
from worksheet_quota_gate import require_room

from fli_demo.section_discovery import load_sections
from fli_demo.worksheet_cell_receipts import MODES, CellReceiptServer

sys.path.insert(0, str(REPO / "scripts"))
import ask_cell_receipts as client  # noqa: E402
from ask_section_library import citation_check  # noqa: E402

MODEL = "gpt-6-luna"
HERE = Path(__file__).resolve().parent


def order(ids):
    rng = random.Random(12032026)
    jobs = []
    for repeat in (1, 2):
        block = [(q, arm, repeat) for q, arm in itertools.product(sorted(ids), MODES)]
        rng.shuffle(block)
        jobs.extend(block)
    return jobs


def seal(a):
    m = load(PANEL / "manifest.json")
    assert {p.name: digest(p.read_bytes()) for p in CORPUS.glob("*.md")} == m["documents"]
    assert all(m[n + "SHA256"] == digest((PANEL / (n + ".json")).read_bytes()) for n in ("gold", "questions"))
    baseline = load(REPO / "records/local-context-worksheet-cells-20261203.json")["freeze"]
    files = [
        Path(__file__),
        HERE / "worksheet_quota_gate.py",
        STUDY / "worksheet-cell-receipt-protocol.md",
        REPO / "scripts/ask_cell_receipts.py",
        REPO / "src/fli_demo/worksheet_cell_receipts.py",
        STUDY / "evaluation/benchmark_cell_receipts.py",
        REPO / "tests/test_worksheet_cell_receipts.py",
    ]
    files += list((CORPUS.parent / "originals").glob("*.xlsx"))
    files += list((CORPUS.parent / "provenance").glob("*.grid.json"))
    files += [REPO / k for k in baseline["implementation"] if k.endswith(".py")]
    files += [STUDY / "public_census/verify_cohort.py", HERE / "score_pilot.py"]
    return {
        "implementation": {str(p.relative_to(REPO)): digest(p.read_bytes()) for p in sorted(set(files))},
        "manifest": m,
        "methods": list(MODES),
        "answerModel": MODEL,
        "judge": JUDGE,
        "repeats": 2,
        "maxSuccessfulCalls": 4,
        "lastAllowed": a.until.isoformat(),
        "stopAtMeterPercent": 70,
        "prompt": client.TEMPLATE,
        "jobs": [list(j) for j in order([q["id"] for q in load(PANEL / "questions.json")])],
    }


def install_gate(a):
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI unavailable")
    folder = a.work / "gate-bin"
    folder.mkdir(exist_ok=True)
    target = folder / "codex"
    text = (
        "#!/bin/sh\nexec "
        + shlex.quote(sys.executable)
        + " "
        + shlex.quote(str(HERE / "worksheet_quota_gate.py"))
        + ' "$@"\n'
    )
    target.write_text(text)
    target.chmod(0o700)
    os.environ.update(
        FLI_CELL_CODEX=str(Path(executable).resolve()),
        FLI_CELL_METER=str(a.quota_state.resolve()),
        FLI_CELL_WORK=str(a.work.resolve()),
        FLI_CELL_UNTIL=a.until.isoformat(),
        PATH=str(folder) + os.pathsep + os.environ["PATH"],
    )


def folder(a, job):
    q, arm, repeat = job
    return a.work / "sessions" / f"r{repeat}" / arm / q


def capture(a, j, q):
    _, arm, _ = j
    where = folder(a, j)
    if not (where / "trace.json").exists():
        require_room(a)
        client.run(CORPUS, arm, MODEL, q["question"], where)
    print("captured", *j, flush=True)


def replay_call(server, tool, args, packet=None):
    try:
        local = server.call(tool, args)
    except ValueError as err:
        if packet is not None:
            raise
        return None, str(err)
    return local, None


def inspect(a, j, q, sections, grade):
    key, arm, rep = j
    where = folder(a, j)
    t = client.read_attempt(CORPUS, arm, MODEL, q["question"], where)
    server = CellReceiptServer(CORPUS, arm)
    actions, sources = [], []
    for call in t["calls"]:
        tool, args = call["tool"], call["arguments"]
        packet = evidence(call)
        expected, err = replay_call(server, tool, args, packet)
        event = {"tool": tool, "arguments": args, "nativeStatus": call["status"]}
        if packet is None:
            event["localRejection" if err else "missingPacket"] = err or True
        else:
            assert packet == expected
            check_source_values(packet["sources"], CORPUS)
            sources.extend(packet["sources"])
            data = encode(packet)
            event.update(
                packetSHA256=digest(data.encode()),
                packetBytes=len(data.encode()),
                visiblePacketTokens=len(TOKENIZER.encode(data, disallowed_special=())),
                sourceCitations=[s["citation"] for s in packet["sources"]],
                eligibleHandles=sum(len(x["cells"]) for x in packet.get("cellCitations", {}).values()),
            )
        actions.append(event)
    assert t["evidenceCalls"] == sum("packetSHA256" in v for v in actions) <= 4
    path = where / "grade.json"
    if grade and not path.exists():
        require_room(a)
        # No receipt index or tool name enters the independent graders' packets.
        note = (
            " For source support, if the answer explicitly assigns a claim to a physical worksheet cell, verify "
            "that specific cell under its original headings. Grade factual correctness separately."
        )
        rubric = {**q, "claims": [{**f, "fact": f["fact"] + note} for f in q["claims"]]}
        g = review_union(
            rubric,
            normalize_citation_dashes(t["answer"]),
            sources,
            CORPUS,
            where / "judges",
            a.quota_state,
            a.until,
            sections,
        )
        save(path, g)
    g = load(path)
    row = {
        k: t[k]
        for k in (
            "question",
            "rawAnswer",
            "answer",
            "evidenceCalls",
            "usedReceipts",
            "citationIssue",
            "usage",
            "exitCode",
            "attemptStatus",
            "promptSHA256",
            "eventsSHA256",
            "elapsedSeconds",
        )
    }
    return {
        **row,
        "id": key,
        "config": arm,
        "repeat": rep,
        "model": MODEL,
        "calls": actions,
        "sessionSHA256": digest(t["session"].encode()) if t["session"] else None,
        "openingVerbatim": bool(
            actions and actions[0]["tool"] == "search_passages" and actions[0]["arguments"] == {"query": q["question"]}
        ),
        "grade": g["grade"],
        "review": {k: v for k, v in g.items() if k != "grade"},
        "pass": bool(g["pass"] and t["attemptStatus"] == "completed" and sources and not t["citationIssue"]),
    }


def stats(rows):
    out = {}
    pairs = {}
    for arm in MODES:
        group = [r for r in rows if r["config"] == arm]
        totals = Counter()
        for r in group:
            totals.update(r["usage"])
            pairs.setdefault((r["id"], r["repeat"]), {})[arm] = r["pass"]
        out[arm] = {
            "sessions": len(group),
            "strict": sum(r["pass"] for r in group),
            "allRequestedFactsCorrect": sum(
                bool(r["grade"]["claims"]) and all(c["correct"] for c in r["grade"]["claims"]) for r in group
            ),
            "materialExtras": sum(r["grade"]["materialExtra"] for r in group),
            "withExplicitHandle": sum(bool(r["usedReceipts"]) for r in group),
            "handlesCited": sum(len(r["usedReceipts"]) for r in group),
            "sessionsWithEligibleHandles": sum(any(x.get("eligibleHandles", 0) for x in r["calls"]) for r in group),
            "usedWorksheet": sum(
                any(c["tool"] == "search_worksheet" and "packetSHA256" in c for c in r["calls"]) for r in group
            ),
            "usedCellRead": sum(
                any(c["tool"] == "read_worksheet_cells" and "packetSHA256" in c for c in r["calls"]) for r in group
            ),
            "citationErrors": sum(bool(r["citationIssue"]) for r in group),
            "verbatimOpening": sum(r["openingVerbatim"] for r in group),
            "providerUsage": dict(totals),
            "calls": sum(len(r["calls"]) for r in group),
            "packetBytes": sum(c.get("packetBytes", 0) for r in group for c in r["calls"]),
            "packetTokens": sum(c.get("visiblePacketTokens", 0) for r in group for c in r["calls"]),
            "medianSeconds": median(r["elapsedSeconds"] for r in group) if group else None,
        }
    out["paired"] = {k: [] for k in ("wins", "losses", "ties", "incomplete")}
    for (qid, rep), z in sorted(pairs.items()):
        kind = (
            "incomplete"
            if len(z) < 2
            else "ties"
            if z[MODES[0]] == z[MODES[1]]
            else "wins"
            if z[MODES[1]]
            else "losses"
        )
        out["paired"][kind].append([qid, rep])
    return out


def portable(report):
    assert stats(report["trials"]) == report["byConfig"]
    order = {tuple(j): n for n, j in enumerate(report["freeze"]["jobs"])}
    observed = [(r["id"], r["config"], r["repeat"]) for r in report["trials"]]
    assert len(set(observed)) == len(observed) and observed == sorted(observed, key=order.__getitem__)
    sessions = [r["sessionSHA256"] for r in report["trials"] if r.get("sessionSHA256")]
    assert len(set(sessions)) == len(sessions)
    for k, sig in report["freeze"]["implementation"].items():
        assert digest((REPO / k).read_bytes()) == sig, k
    questions = {q["id"]: q["question"] for q in load(PANEL / "questions.json")}
    packets = 0
    for r in report["trials"]:
        assert (
            questions[r["id"]] == r["question"]
            and digest((client.TEMPLATE + r["question"]).encode()) == r["promptSHA256"]
        )
        server = CellReceiptServer(CORPUS, r["config"])
        receipts = []
        wire = []
        for c in r["calls"]:
            data, err = replay_call(server, c["tool"], c["arguments"])
            if "packetSHA256" in c:
                assert data is not None and digest(encode(data).encode()) == c["packetSHA256"]
                check_source_values(data["sources"], CORPUS)
                assert [s["citation"] for s in data["sources"]] == c["sourceCitations"]
                wire.append({"status": "completed", "result": {"structured_content": data}})
                receipts.append(data)
                packets += 1
            elif c.get("localRejection"):
                assert c["localRejection"] == err
        rendered, used, issue = server.resolve(r["rawAnswer"], receipts)
        assert (rendered, used, issue or citation_check(rendered, wire)) == (
            r["answer"],
            r["usedReceipts"],
            r["citationIssue"],
        )
    return packets


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "all", "publish", "replay"])
    for key in ("work", "quota-state", "output"):
        p.add_argument("--" + key, required=True, type=Path)
    p.add_argument("--until", required=True, type=datetime.fromisoformat)
    p.add_argument("--workers", type=int, default=5)
    a = p.parse_args()
    assert a.until.tzinfo and 1 <= a.workers <= 8 and not a.work.resolve().is_relative_to(REPO)
    if a.stage == "replay":
        print("Replayed exact worksheet source packets:", portable(load(a.output)))
        return
    seal_path = a.work / "freeze.json"
    wanted = seal(a)
    if a.stage == "freeze" and not seal_path.exists():
        save(seal_path, wanted)
    assert load(seal_path) == wanted
    if a.stage == "freeze":
        return
    gold = {q["id"]: q for q in load(PANEL / "gold.json")}
    jobs = [tuple(x) for x in wanted["jobs"]]
    sections = {s.reference: s for s in load_sections(CORPUS)}
    if a.stage == "all":
        install_gate(a)
        check_login()
        require_room(a, True)
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            for rep in (1, 2):
                block = [j for j in jobs if j[2] == rep]
                list(pool.map(lambda j: capture(a, j, gold[j[0]]), block))
                list(pool.map(lambda j: inspect(a, j, gold[j[0]], sections, True), block))
                print("reviewed repetition", rep, flush=True)
        require_room(a, True)
        return
    complete = [j for j in jobs if (folder(a, j) / "grade.json").exists()]
    rows = [inspect(a, j, gold[j[0]], sections, False) for j in complete]
    acquired = [list(j) for j in jobs if (folder(a, j) / "trace.json").exists()]
    out = {
        "study": "Paired Census workbook cell citations, previously consumed questions",
        "freeze": wanted,
        "trials": rows,
        "capturedFirstAttempts": acquired,
        "unclosedJobs": [list(j) for j in jobs if j not in complete],
        "byConfig": stats(rows),
        "azureSpendUSD": 0,
    }
    packet_count = portable(out)
    out["verifiedOriginalPackets"] = packet_count
    save(a.output, out)
    print(encode(out["byConfig"]))


if __name__ == "__main__":
    main()
