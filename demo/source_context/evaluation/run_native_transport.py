"""Measure actual native MCP field delivery, model usage and byte counts with an objective source-bound proof."""

import argparse
import itertools
import json
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from native_transport_server import (
    DESCRIPTION,
    FIXTURES,
    MODES,
    ROOT,
    TOOL,
    digest,
    encoded,
    source_packet,
    tagged_packet,
    wire_result,
)

sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import check_login, clean_env, load, save  # noqa: E402
from run_source_context import MODELS, ContextPilot  # noqa: E402

PROMPT = (
    "Call the source_packet MCP tool read_packet exactly once with no arguments. "
    "From its result, return the value of deliveryProof exactly as printed, with no other words or formatting. "
    "If you cannot see that value, return UNAVAILABLE. Use no other tools."
)
HERE = Path(__file__).resolve().parent


def jobs():
    matrix = list(itertools.product(MODELS, FIXTURES, MODES, (1, 2)))
    random.Random(65213).shuffle(matrix)
    return matrix


def seal():
    paths = [Path(__file__), HERE / "native_transport_server.py", HERE.parent / "native-transport-protocol.md"]
    return {
        "prompt": PROMPT,
        "tool": TOOL,
        "description": DESCRIPTION,
        "jobs": [list(j) for j in jobs()],
        "originalSourcePacketSHA256": {s: digest(encoded(source_packet(s)).encode()) for s in FIXTURES},
        "programs": {str(f.relative_to(ROOT)): digest(f.read_bytes()) for f in paths},
    }


def run_one(a, guard, job):
    model, size, mode, repeat = job
    folder = a.work / "-".join(map(str, job))
    if (folder / "run.json").exists():
        return
    if folder.exists():
        raise ValueError("An incomplete private attempt requires explicit inspection: " + str(folder))
    guard.guard()
    folder.mkdir(parents=True)
    cmd = ["codex", "--no-daemon", "-a", "never"]
    for f in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        cmd += ["--disable", f]
    cmd += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "-s", "read-only", "-m", model]
    settings = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "web_search": "disabled",
        "model_reasoning_effort": "medium",
        "mcp_servers.source_packet.command": sys.executable,
        "mcp_servers.source_packet.args": [
            str(HERE / "native_transport_server.py"),
            "--size",
            size,
            "--mode",
            mode,
            "--repeat",
            str(repeat),
            "--wire",
            str(folder / "wire.jsonl"),
        ],
    }
    for k, v in settings.items():
        cmd += ["-c", k + "=" + json.dumps(v)]
    with tempfile.TemporaryDirectory(prefix="fli-wire-") as neutral:
        start = time.monotonic()
        try:
            r = subprocess.run(
                cmd + ["--json", "-C", neutral, "-"],
                input=PROMPT.encode(),
                capture_output=True,
                cwd=neutral,
                env=clean_env(),
                timeout=300,
            )
            code, out, err = r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired as e:
            code, out, err = 124, e.stdout or b"", e.stderr or b""
        elapsed = round(time.monotonic() - start, 3)
    (folder / "events.jsonl").write_bytes(out)
    (folder / "stderr.txt").write_bytes(err)
    save(
        folder / "run.json",
        {
            "job": list(job),
            "elapsedSeconds": elapsed,
            "exitCode": code,
            "eventsSHA256": digest(out),
            "promptSHA256": digest(PROMPT.encode()),
        },
    )
    print("completed", *job, code, flush=True)


def clean_call(item, data):
    # Only these public source records and local per-turn item ordinals enter the portable artifact.
    assert re.fullmatch(r"item_\d+", item["id"]) and item["type"] == "mcp_tool_call"
    assert (item["server"], item["tool"], item["arguments"]) == ("source_packet", TOOL, {})
    result = item.get("result") or {}
    if item.get("error") or result.get("is_error") or item.get("status") != "completed":
        return False
    assert set(item) <= {"id", "type", "server", "tool", "arguments", "result", "error", "status"}
    assert set(result) <= {"content", "structured_content", "is_error"}
    for content in result.get("content") or []:
        if content != {"type": "text", "text": encoded(data)}:
            return False
    if result.get("structured_content") is not None and result["structured_content"] != data:
        return False
    return True


def inspect(a, job):
    model, size, mode, repeat = job
    folder = a.work / "-".join(map(str, job))
    original = source_packet(size)
    data = tagged_packet(original, repeat)
    run = load(folder / "run.json")
    assert run["job"] == list(job) and run["promptSHA256"] == digest(PROMPT.encode())
    raw = (folder / "events.jsonl").read_bytes()
    assert run["eventsSHA256"] == digest(raw)
    ev = [(json.loads(s), s) for s in raw.splitlines(keepends=True) if s.strip().startswith(b"{")]
    usage_events = [e for e, _ in ev if e["type"] == "turn.completed"]
    assert len(usage_events) <= 1
    for e in usage_events:
        assert set(e) == {"type", "usage"} and all(isinstance(v, int) and v >= 0 for v in e["usage"].values())
    seen = [e["thread_id"] for e, _ in ev if e["type"] == "thread.started"]
    assert len(seen) <= 1
    calls, answers = [], []
    for e, s in ev:
        if e["type"] != "item.completed":
            continue
        i = e["item"]
        assert i["type"] in {"mcp_tool_call", "agent_message", "reasoning", "error", "plan"}
        if i["type"] == "agent_message":
            answers.append(i["text"])
        if i["type"] == "mcp_tool_call":
            safe = clean_call(i, data)
            record = {"bytes": len(s), "sha256": digest(s), "publicEvent": e if safe else None}
            if safe:
                assert s == (encoded(e) + "\n").encode()
            calls.append(record)
    lines = (folder / "wire.jsonl").read_bytes().splitlines(keepends=True) if (folder / "wire.jsonl").exists() else []
    wire = []
    for s in lines:
        message = json.loads(s)
        assert type(message["id"]) is int
        ok = message.get("result") == wire_result(data, mode)
        if ok:
            expected = {"jsonrpc": "2.0", "id": message["id"], "result": wire_result(data, mode)}
            assert (encoded(expected) + "\n").encode() == s
        wire.append({"requestId": message["id"], "matchesExpectedResult": ok, "bytes": len(s), "sha256": digest(s)})
    final = answers[-1].strip() if answers else ""
    proof = data["deliveryProof"]
    return {
        "model": model,
        "size": size,
        "mode": mode,
        "repeat": repeat,
        "sourceBytes": len(encoded(original).encode()),
        "sourceTextBytes": sum(len(s["text"].encode()) for s in original["sources"]),
        "packetBytesWithProof": len(encoded(data).encode()),
        "proof": proof,
        "answerSHA256": digest(final.encode()),
        "answerClass": "exact"
        if final == proof
        else "contains_proof"
        if proof in final
        else "unavailable"
        if final == "UNAVAILABLE"
        else "other",
        "proofExact": bool(final == proof and any(w["matchesExpectedResult"] for w in wire)),
        "wire": wire,
        "nativeMCPEvents": calls,
        "usage": usage_events[0]["usage"] if usage_events else {},
        "sessionSHA256": digest(seen[0].encode()) if seen else None,
        "providerCompleted": bool(run["exitCode"] == 0 and seen and usage_events),
        "elapsedSeconds": run["elapsedSeconds"],
        "eventsSHA256": run["eventsSHA256"],
        "promptSHA256": run["promptSHA256"],
    }


def metrics(rows):
    out = {}
    for m in MODELS:
        out[m] = {}
        for mode in MODES:
            r = [v for v in rows if (v["model"], v["mode"]) == (m, mode)]
            stats = {}
            for size, group in [("all", r)] + [(s, [v for v in r if v["size"] == s]) for s in FIXTURES]:
                tokens = Counter()
                for x in group:
                    tokens.update(x["usage"])
                stats[size] = {
                    "n": len(group),
                    "proofExact": sum(x["proofExact"] for x in group),
                    "providerCompleted": sum(x["providerCompleted"] for x in group),
                    "medianSeconds": round(median(x["elapsedSeconds"] for x in group), 3),
                    "wireBytes": sum(w["bytes"] for x in group for w in x["wire"]),
                    "nativeMCPEventBytes": sum(w["bytes"] for x in group for w in x["nativeMCPEvents"]),
                    "providerTokens": dict(tokens),
                }
            out[m][mode] = stats
    return out


def replay(report):
    assert report["freeze"] == seal()
    rows = report["trials"]
    assert [(x["model"], x["size"], x["mode"], x["repeat"]) for x in rows] == jobs()
    sessions = [v["sessionSHA256"] for v in rows if v["sessionSHA256"]]
    assert len(sessions) == len(set(sessions)) and report["metrics"] == metrics(rows)
    count = 0
    for t in rows:
        data = tagged_packet(source_packet(t["size"]), t["repeat"])
        assert data["deliveryProof"] == t["proof"] and t["promptSHA256"] == digest(PROMPT.encode())
        assert t["proofExact"] == (
            t["answerSHA256"] == digest(t["proof"].encode()) and any(x["matchesExpectedResult"] for x in t["wire"])
        )
        for x in t["wire"]:
            if x["matchesExpectedResult"]:
                msg = {"jsonrpc": "2.0", "id": x["requestId"], "result": wire_result(data, t["mode"])}
                raw = (encoded(msg) + "\n").encode()
                assert len(raw) == x["bytes"] and digest(raw) == x["sha256"]
        for x in t["nativeMCPEvents"]:
            if x["publicEvent"] is not None:
                assert clean_call(x["publicEvent"]["item"], data)
                raw = (encoded(x["publicEvent"]) + "\n").encode()
                assert len(raw) == x["bytes"] and digest(raw) == x["sha256"]
                count += 1
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "run", "publish", "replay"))
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--quota-state", type=Path)
    p.add_argument("--until", type=datetime.fromisoformat)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    assert not a.work.resolve().is_relative_to(ROOT)
    if a.stage == "replay":
        print("Verified", replay(load(a.output)), "public native MCP tool events.")
        return
    h = a.work / "freeze.json"
    if a.stage == "freeze" and not h.exists():
        save(h, seal())
    assert load(h) == seal()
    if a.stage == "run":
        if not a.quota_state or not a.until or not a.until.tzinfo or not 1 <= a.workers <= 6:
            p.error("Supply the quota ledger, cutoff and worker limit")
        check_login()
        guard = SimpleNamespace(until=a.until, quota_state=a.quota_state, work=a.work)
        guard.guard = lambda force=False: ContextPilot.guard(guard, force)
        guard.guard(True)
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            list(pool.map(lambda j: run_one(a, guard, j), jobs()))
        guard.guard(True)
    if a.stage == "publish":
        rows = [inspect(a, j) for j in jobs()]
        version = subprocess.run(["codex", "--version"], capture_output=True, text=True, check=True).stdout.strip()
        r = {
            "study": "Native MCP structured vs text delivery",
            "freeze": load(h),
            "clientVersion": version,
            "trials": rows,
            "metrics": metrics(rows),
            "azureSpendUSD": 0,
        }
        print("Verified", replay(r), "public native MCP tool events.")
        save(a.output, r)


if __name__ == "__main__":
    main()
